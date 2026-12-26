// Odin picks its formatters and serializers with Type.MakeGenericType at run time. Ahead-of-time code has only the
// instantiations the program names, so this adds a method to Assembly-CSharp that names one for every type in the
// game's Odin data (work/odin_types.py lists them), following FormatterLocator.CreateFormatter and Serializer.Create.
// The method is never called.
using System;
using System.Collections.Generic;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

namespace MrbUpgrade
{
    static class OdinRoots
    {
        static readonly HashSet<string> Primitive = new HashSet<string> { "System.Boolean", "System.Byte", "System.SByte", "System.Char",
            "System.Int16", "System.UInt16", "System.Int32", "System.UInt32", "System.Int64", "System.UInt64", "System.Single",
            "System.Double", "System.Decimal", "System.String", "System.IntPtr", "System.UIntPtr", "System.Guid" };

        public static void Add(List<AssemblyDefinition> inputs, List<string> names, List<string> generics, TypeIndex index, Resolver resolver, Action<string, int> hit)
        {
            var module = inputs.First(a => a.Name.Name == "Assembly-CSharp").MainModule;
            var odin = inputs.First(a => a.Name.Name == "Sirenix.Serialization").MainModule;
            var holder = new TypeDefinition("BlasCompat", "OdinRoots", TypeAttributes.Class | TypeAttributes.NotPublic | TypeAttributes.Abstract | TypeAttributes.Sealed, module.TypeSystem.Object);
            module.Types.Add(holder);
            var method = new MethodDefinition("Roots", MethodAttributes.Static | MethodAttributes.Public | MethodAttributes.HideBySig, module.TypeSystem.Void);
            holder.Methods.Add(method);
            var il = method.Body.GetILProcessor();
            var made = new HashSet<string>();
            var boxed = new HashSet<string>();

            void New(string generic, params TypeReference[] args)
            {
                var def = odin.GetType("Sirenix.Serialization." + generic) ?? throw new UpgradeException("no Odin type " + generic);
                var inst = Instance(def, args.Select(a => module.ImportReference(a)));
                if (!made.Add(inst.FullName)) return;
                var ctor = def.Methods.First(m => m.IsConstructor && !m.IsStatic && m.Parameters.Count == 0);
                var r = new MethodReference(".ctor", module.TypeSystem.Void, module.ImportReference(inst)) { HasThis = true };
                il.Emit(OpCodes.Newobj, r);
                il.Emit(OpCodes.Pop);
            }

            // Odin reads struct fields through reflection, which boxes them: each needs a box somewhere in the program.
            void Box(TypeReference t)
            {
                var local = new VariableDefinition(module.ImportReference(t));
                method.Body.Variables.Add(local);
                method.Body.InitLocals = true;
                il.Emit(OpCodes.Ldloc, local);
                il.Emit(OpCodes.Box, local.VariableType);
                il.Emit(OpCodes.Pop);
            }

            TypeDefinition Find(string name)
            {
                name = name.Replace('+', '/');
                foreach (var a in inputs) if (a.MainModule.GetType(name) is TypeDefinition d) return d;
                return index.Find(name) ?? index.Type(name);
            }

            // Reflection names: N`2[[A, asm],[B, asm]], asm and X[] or X[,].
            TypeReference Parse(string s)
            {
                s = s.Trim();
                int open = s.IndexOf("[["), end;
                if (open < 0)
                {
                    end = s.IndexOf(',', s.IndexOf(']') + 1);
                    var bare = end < 0 ? s : s.Substring(0, end);
                    if (bare.EndsWith("]"))
                    {
                        int b = bare.LastIndexOf('[');
                        return new ArrayType(Find(bare.Substring(0, b)), bare.Length - b - 1);
                    }
                    return Find(bare);
                }
                var args = new List<TypeReference>();
                int depth = 0, start = 0;
                for (int i = open + 1; i < s.Length; i++)
                {
                    if (s[i] == '[' && depth++ == 0) start = i + 1;
                    else if (s[i] == ']')
                    {
                        if (depth == 0) break;
                        if (--depth == 0) args.Add(Parse(s.Substring(start, i - start)));
                    }
                }
                return Instance(Find(s.Substring(0, open)), args);
            }

            var seen = new HashSet<string>();
            void Root(TypeReference t)
            {
                if (t.ContainsGenericParameter || Primitive.Contains(t.FullName) || !seen.Add(t.FullName)) return;
                if (t is ArrayType a)
                {
                    if (a.Rank > 1) New("MultiDimensionalArrayFormatter`2", a, a.ElementType);
                    else if (Primitive.Contains(a.ElementType.FullName) && a.ElementType.FullName != "System.String") New("PrimitiveArrayFormatter`1", a.ElementType);
                    else New("ArrayFormatter`1", a.ElementType);
                    New("ComplexTypeSerializer`1", a);
                    Root(a.ElementType);
                    return;
                }
                if (t is GenericInstanceType g)
                {
                    switch (g.ElementType.FullName)
                    {
                        case "System.Collections.Generic.Dictionary`2":
                            New("DictionaryFormatter`2", g.GenericArguments[0], g.GenericArguments[1]);
                            New("ComplexTypeSerializer`1", Instance(index.Type("System.Collections.Generic.IEqualityComparer`1"), new[] { g.GenericArguments[0] }));
                            break;
                        case "System.Collections.Generic.List`1": New("ListFormatter`1", g.GenericArguments[0]); break;
                        default: return;
                    }
                    New("ComplexTypeSerializer`1", g);
                    foreach (var x in g.GenericArguments) Root(x);
                    return;
                }
                var d = t.Resolve();
                if (d == null) return;
                if (d.IsEnum) { New("EnumSerializer`1", t); return; }
                New("ComplexTypeSerializer`1", t);
                if (IsUnityObject(d) || !inputs.Contains(d.Module.Assembly)) return; // a reference, or a type with its own formatter
                if (d.IsAbstract || d.IsInterface) return;
                New("ReflectionFormatter`1", t);
                if (d.IsValueType) Box(t);
                for (var b = d; b != null && b.FullName != "System.Object" && b.FullName != "System.ValueType"; b = b.BaseType?.Resolve())
                    foreach (var f in b.Fields) if (!f.IsStatic && !f.IsNotSerialized) Root(f.FieldType);
            }

            foreach (var n in names) Root(Parse(n));
            // Instantiate serializes a live script with Odin, whatever its saved data held: the fields' own types too.
            int scripts = 0;
            foreach (var t in inputs.SelectMany(x => Scan.AllTypes(x.MainModule)).Where(t => t.IsClass && !t.HasGenericParameters).ToList())
            {
                var chain = new List<TypeDefinition>();
                var b = t;
                while (b != null && b.Namespace != "Sirenix.OdinInspector") { chain.Add(b); b = b.BaseType?.Resolve(); }
                if (b == null || !b.Name.StartsWith("Serialized") || chain.Count == 0) continue;
                scripts++;
                foreach (var f in chain.SelectMany(x => x.Fields))
                {
                    if (f.IsStatic || f.IsNotSerialized || f.FieldType.ContainsGenericParameter) continue;
                    if (!f.IsPublic && !f.CustomAttributes.Any(x => x.AttributeType.Name == "SerializeField" || x.AttributeType.Name == "OdinSerializeAttribute")) continue;
                    if (f.FieldType.IsValueType && boxed.Add(f.FieldType.FullName)) Box(f.FieldType);
                    Root(f.FieldType);
                }
            }
            if (scripts == 0) throw new UpgradeException("no Odin scripts found");
            hit("odin scripts", scripts);
            // Other generic types that only the data names (NodeCanvas' Variable<T> in its graphs): one `new` each.
            foreach (var n in generics)
            {
                var t = (GenericInstanceType)Parse(n);
                if (!made.Add(t.FullName)) continue;
                var inst = Instance(module.ImportReference(t.ElementType), t.GenericArguments.Select(a => module.ImportReference(a)));
                if (!t.Resolve().Methods.Any(m => m.IsConstructor && !m.IsStatic && m.Parameters.Count == 0)) throw new UpgradeException(n + ": no parameterless constructor");
                il.Emit(OpCodes.Newobj, new MethodReference(".ctor", module.TypeSystem.Void, inst) { HasThis = true });
                il.Emit(OpCodes.Pop);
            }
            New("ComplexTypeSerializer`1", module.TypeSystem.Object);
            Box(odin.GetType("Sirenix.Serialization.SerializationData"));  // the field Odin's own base classes serialize
            foreach (var f in Locator(inputs, odin, hit))
            {
                il.Emit(OpCodes.Newobj, module.ImportReference(f.Methods.First(m => m.IsConstructor && !m.IsStatic && m.Parameters.Count == 0)));
                il.Emit(OpCodes.Pop);
            }
            il.Emit(OpCodes.Ret);
            hit("odin roots", made.Count);
        }

        // FormatterLocator's static constructor scans every type of every assembly for formatter attributes. Its result
        // never changes, so it is worked out here and written as two dictionaries. Returns the non-generic formatters.
        static List<TypeDefinition> Locator(List<AssemblyDefinition> inputs, ModuleDefinition odin, Action<string, int> hit)
        {
            var locator = odin.GetType("Sirenix.Serialization.FormatterLocator");
            var cctor = locator.Methods.Single(m => m.Name == ".cctor");
            var custom = new Dictionary<string, (int Priority, TypeReference Key, TypeDefinition Formatter)>();
            var generic = new Dictionary<string, (int Priority, TypeReference Key, TypeDefinition Formatter)>();
            foreach (var t in inputs.SelectMany(a => Scan.AllTypes(a.MainModule)).Where(t => t.IsClass && !t.IsAbstract))
                for (var b = t; b != null; b = b.BaseType?.Resolve())
                {
                    var at = b.CustomAttributes.FirstOrDefault(x => x.AttributeType.Name == "CustomFormatterAttribute" || x.AttributeType.Name == "CustomGenericFormatterAttribute");
                    if (at == null) continue;
                    int priority = at.ConstructorArguments.Where(x => x.Value is int).Select(x => (int)x.Value).FirstOrDefault();
                    bool open = at.AttributeType.Name == "CustomGenericFormatterAttribute";
                    if (open != t.HasGenericParameters) break;
                    if (open && t.Module != odin) throw new UpgradeException(t.FullName + ": a generic Odin formatter outside Sirenix.Serialization");
                    var key = open ? (TypeReference)at.ConstructorArguments.First(x => x.Value is TypeReference).Value : Formatted(t);
                    if (key == null || !open && !t.Methods.Any(m => m.IsConstructor && !m.IsStatic && m.IsPublic && m.Parameters.Count == 0)) break;
                    var into = open ? generic : custom;
                    if (!into.TryGetValue(key.FullName, out var had) || priority > had.Priority) into[key.FullName] = (priority, key, t);
                    break;
                }
            if (custom.Count == 0 || generic.Count == 0) throw new UpgradeException("no Odin formatters found");

            var old = cctor.Body.Instructions.Where(i => i.OpCode == OpCodes.Stsfld).Select(i => (FieldReference)i.Operand).ToList();
            FieldReference Field(string n) => old.Single(f => f.Name == n);
            var fromHandle = cctorCalls(locator, "System.Type", "GetTypeFromHandle");
            cctor.Body = new MethodBody(cctor);
            var il = cctor.Body.GetILProcessor();
            il.Emit(OpCodes.Newobj, new MethodReference(".ctor", odin.TypeSystem.Void, odin.TypeSystem.Object) { HasThis = true });
            il.Emit(OpCodes.Stsfld, Field("LOCK"));
            void Create(string field)
            {
                il.Emit(OpCodes.Newobj, new MethodReference(".ctor", odin.TypeSystem.Void, Field(field).FieldType) { HasThis = true });
            }
            Create("Formatters"); il.Emit(OpCodes.Stsfld, Field("Formatters"));
            foreach (var (field, table) in new[] { ("CustomFormatterTypes", custom), ("CustomGenericFormatterTypes", generic) })
            {
                Create(field);
                var type = (GenericInstanceType)Field(field).FieldType;
                var set = new MethodReference("set_Item", odin.TypeSystem.Void, type) { HasThis = true };
                foreach (var gp in type.ElementType.Resolve().GenericParameters) set.Parameters.Add(new ParameterDefinition(odin.ImportReference(gp, odin.ImportReference(type.ElementType.Resolve()))));
                foreach (var e in table.Values)
                {
                    il.Emit(OpCodes.Dup);
                    il.Emit(OpCodes.Ldtoken, odin.ImportReference(e.Key)); il.Emit(OpCodes.Call, fromHandle);
                    if (e.Formatter.Module == odin) { il.Emit(OpCodes.Ldtoken, e.Formatter); il.Emit(OpCodes.Call, fromHandle); }
                    else  // its assembly refers to this one, so by name
                    {
                        il.Emit(OpCodes.Ldstr, e.Formatter.FullName + ", " + e.Formatter.Module.Assembly.Name.Name);
                        var get = new MethodReference("GetType", fromHandle.ReturnType, fromHandle.DeclaringType);
                        get.Parameters.Add(new ParameterDefinition(odin.TypeSystem.String));
                        il.Emit(OpCodes.Call, get);
                    }
                    il.Emit(OpCodes.Callvirt, set);
                    Console.WriteLine($"  odin formatter {e.Key.FullName} -> {e.Formatter.Name}");
                }
                il.Emit(OpCodes.Stsfld, Field(field));
            }
            il.Emit(OpCodes.Ret);
            hit("odin formatter table", custom.Count + generic.Count);
            return custom.Values.Select(e => e.Formatter).ToList();
        }

        static MethodReference cctorCalls(TypeDefinition t, string type, string name) =>
            t.Methods.Where(m => m.HasBody).SelectMany(m => m.Body.Instructions).Select(i => i.Operand).OfType<MethodReference>()
                .First(m => m.DeclaringType.FullName == type && m.Name == name);

        // T of the BaseFormatter<T>, MinimalBaseFormatter<T> or IFormatter<T> a non-generic formatter derives from.
        static TypeReference Formatted(TypeDefinition t)
        {
            var args = new Dictionary<string, TypeReference>();
            TypeReference Sub(TypeReference r) => r is GenericParameter p && args.TryGetValue(p.Name, out var a) ? a : r;
            for (var d = t; d != null;)
            {
                var i = d.Interfaces.Select(x => x.InterfaceType).OfType<GenericInstanceType>().FirstOrDefault(x => x.ElementType.FullName == "Sirenix.Serialization.IFormatter`1");
                if (i != null) return Sub(i.GenericArguments[0]);
                var b = d.BaseType; var bd = b?.Resolve(); var next = new Dictionary<string, TypeReference>();
                if (b is GenericInstanceType g) for (int n = 0; n < g.GenericArguments.Count; n++) next[bd.GenericParameters[n].Name] = Sub(g.GenericArguments[n]);
                args = next; d = bd;
            }
            return null;
        }

        static GenericInstanceType Instance(TypeReference def, IEnumerable<TypeReference> args)
        {
            var r = new GenericInstanceType(def);
            foreach (var a in args) r.GenericArguments.Add(a);
            return r;
        }

        static bool IsUnityObject(TypeDefinition d)
        {
            for (var t = d; t != null; t = t.BaseType?.Resolve()) if (t.FullName == "UnityEngine.Object") return true;
            return false;
        }
    }
}
