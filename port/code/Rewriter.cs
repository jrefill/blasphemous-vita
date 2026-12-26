// The code pass: the game's 5.3 assemblies rewritten for the Unity 6000.3 Mono player (docs/upgrade.md, "Code").
//
//   rewrite --game <5.3 Managed> --out <dir> --table <retarget.json> --compat <MrbCompat.dll> --search <dir>...
//
// In order:
//  1. renames (Assembly-CSharp -> MRB.Game ...), in the assemblies and in every reference to them;
//  2. the table's string, member and type rules (each must match, or the pass fails);
//  3. the table's P/Invoke stubs (Steamworks.NET);
//  4. every type reference is pointed at the assembly that defines it in the target (UnityEngine's facade -> the
//     module, mscorlib 2.0 -> 4.0, System.Core's 3.5 Func/Action -> mscorlib), and unused assembly references go;
//  5. the check: every type and member reference must resolve in the target, none may resolve to an
//     [Obsolete(error: true)] member, and only allowed P/Invokes may remain. Any failure: exit 1, nothing written.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

namespace MrbUpgrade
{
    sealed class Table
    {
        public List<string> Inputs = new List<string>();
        public Dictionary<string, string> Assemblies = new Dictionary<string, string>();
        public List<(string In, string From, string To)> Strings = new List<(string, string, string)>();
        public List<(string From, string To)> Members = new List<(string, string)>();
        public List<(string From, string To)> Types = new List<(string, string)>();
        public HashSet<string> StubModules = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        public HashSet<string> StubTypes = new HashSet<string>();
        // '<type>::<method>': every overload's body becomes a throw (code the port never needs and dn2cpp can't translate).
        public HashSet<string> ThrowMethods = new HashSet<string>();
        // Added calls of static compat methods: at the start of method `At` with its arguments Args, or, if `After` names a
        // local, right after each store to it with the fields Args of the object stored there.
        public List<(string At, int After, List<string> Args, string To)> Calls = new List<(string, int, List<string>, string)>();
        public HashSet<string> RemoveProperties = new HashSet<string>(); // '<type>::<property>', with its accessors
        public List<string> OdinTypes = new List<string>(); // types in the game's Odin data (reflection names); see OdinRoots
        public List<string> GenericRoots = new List<string>();
        // methods that return a delegate made by run-time code generation -> a compat object holding one argument
        public List<(string Method, int Arity, int Arg, string Holder)> Factories = new List<(string, int, int, string)>();
        public HashSet<string> RelaxLayouts = new HashSet<string>(); // assemblies whose struct layouts RelaxLayouts resets
        public HashSet<string> AllowedModules = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        // P/Invoke module -> compat type whose static methods of the same names replace them (FMOD -> the port's runtime)
        public Dictionary<string, string> Redirects = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        // Fields whose type changed: "<declaring type>::<name>" -> (new type, read converter, write converter).
        public List<(string Field, string To, string Read, string Write)> Fields = new List<(string, string, string, string)>();

        // Every section is optional; several files add up (U2 adds retarget-u2.json to retarget.json).
        public static Table Load(IEnumerable<string> files)
        {
            var t = new Table();
            foreach (var file in files)
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(file));
                var r = doc.RootElement;
                JsonElement e;
                if (r.TryGetProperty("inputs", out e)) foreach (var x in e.EnumerateArray()) t.Inputs.Add(x.GetString());
                if (r.TryGetProperty("assemblies", out e)) foreach (var x in e.EnumerateObject()) t.Assemblies[x.Name] = x.Value.GetString();
                if (r.TryGetProperty("strings", out e))
                    foreach (var x in e.EnumerateArray())
                        t.Strings.Add((x.GetProperty("in").GetString(), x.GetProperty("from").GetString(), x.GetProperty("to").GetString()));
                if (r.TryGetProperty("members", out e))
                    foreach (var x in e.EnumerateArray()) t.Members.Add((x.GetProperty("from").GetString(), x.GetProperty("to").GetString()));
                if (r.TryGetProperty("types", out e))
                    foreach (var x in e.EnumerateArray()) t.Types.Add((x.GetProperty("from").GetString(), x.GetProperty("to").GetString()));
                if (r.TryGetProperty("fields", out e))
                    foreach (var x in e.EnumerateArray())
                        t.Fields.Add((x.GetProperty("field").GetString(), x.GetProperty("to").GetString(),
                                      x.GetProperty("read").GetString(), x.GetProperty("write").GetString()));
                if (r.TryGetProperty("stub_pinvoke", out e))
                {
                    foreach (var x in e.GetProperty("modules").EnumerateArray()) t.StubModules.Add(x.GetString());
                    foreach (var x in e.GetProperty("types").EnumerateArray()) t.StubTypes.Add(x.GetString());
                }
                if (r.TryGetProperty("redirect_pinvoke", out e))
                    foreach (var x in e.GetProperty("modules").EnumerateArray()) t.Redirects[x.GetString()] = e.GetProperty("to").GetString();
                if (r.TryGetProperty("remove_properties", out e)) foreach (var x in e.EnumerateArray()) t.RemoveProperties.Add(x.GetString());
                if (r.TryGetProperty("generic_roots", out e)) foreach (var x in e.EnumerateArray()) t.GenericRoots.Add(x.GetString());
                if (r.TryGetProperty("delegate_factories", out e))
                    foreach (var x in e.EnumerateArray())
                        t.Factories.Add((x.GetProperty("method").GetString(), x.GetProperty("arity").GetInt32(), x.GetProperty("arg").GetInt32(), x.GetProperty("holder").GetString()));
                if (r.TryGetProperty("odin_types", out e)) foreach (var x in e.EnumerateArray()) t.OdinTypes.Add(x.GetString());
                if (r.TryGetProperty("relax_layouts", out e)) foreach (var x in e.EnumerateArray()) t.RelaxLayouts.Add(x.GetString());
                if (r.TryGetProperty("calls", out e))
                    foreach (var x in e.EnumerateArray())
                        t.Calls.Add((x.GetProperty("at").GetString(), x.TryGetProperty("after_local", out var l) ? l.GetInt32() : -1,
                                     x.GetProperty("args").EnumerateArray().Select(a => a.ToString()).ToList(), x.GetProperty("to").GetString()));
                if (r.TryGetProperty("throw_methods", out e)) foreach (var x in e.EnumerateArray()) t.ThrowMethods.Add(x.GetString());
                if (r.TryGetProperty("allowed_pinvoke", out e))
                    foreach (var x in e.GetProperty("modules").EnumerateArray()) t.AllowedModules.Add(x.GetString());
            }
            return t;
        }
    }

    static class Rewriter
    {
        // The options menu's "scaling" starts as "scale" instead of "pixel perfect", which leaves the game in a 640x360
        // box on the Vita's 960x544 screen. Screens of a whole multiple of 640x360 look the same either way.
        static void ScaleByDefault(System.Collections.Generic.List<AssemblyDefinition> inputs, Action<string, int> hit)
        {
            var type = inputs.First(a => a.Name.Name == "Assembly-CSharp").MainModule.GetType("Gameplay.UI.Others.MenuLogic.OptionsWidget");
            var field = type.Fields.First(f => f.Name == "currentScalingStrategy");
            var ctor = type.Methods.First(x => x.IsConstructor && !x.IsStatic);
            var il = ctor.Body.GetILProcessor(); var first = ctor.Body.Instructions[0];
            il.InsertBefore(first, il.Create(Mono.Cecil.Cil.OpCodes.Ldarg_0));
            il.InsertBefore(first, il.Create(Mono.Cecil.Cil.OpCodes.Ldc_I4_1));
            il.InsertBefore(first, il.Create(Mono.Cecil.Cil.OpCodes.Stfld, field));
            hit("scale by default", 1);
        }

        // Picking an item up or opening a chest swaps the player for a stand-in whose animation ends by turning the player
        // back on. The game does that at the end of the frame, after drawing, while the stand-in's last frame is already
        // over: one image with neither, held for as long as the save that follows takes. Turned on with the event instead.
        static void ShowPlayerInTime(List<AssemblyDefinition> inputs, Action<string, int> hit)
        {
            var module = inputs.First(a => a.Name.Name == "Assembly-CSharp").MainModule;
            var show = module.GetType("Tools.Level.Interactable").Methods.First(x => x.Name == "ShowPlayer");
            foreach (var name in new[] { "CollectibleItem", "Tools.Level.Interactables.GuiltDropCollectibleItem", "Tools.Level.Interactables.Chest" })
            {
                var body = module.GetType(name).Methods.First(x => x.Name == "InteractionEnd").Body;
                var il = body.GetILProcessor(); var first = body.Instructions[0];
                il.InsertBefore(first, il.Create(OpCodes.Ldarg_0));
                il.InsertBefore(first, il.Create(OpCodes.Ldc_I4_1));
                il.InsertBefore(first, il.Create(OpCodes.Callvirt, show));
                hit("show player in time", 1);
            }
        }

        // After a room loads, the game keeps the screen black until it runs at 50 fps, for 3 seconds at most. A room that
        // stays below 50 on the Vita always took the 3 seconds. 40 fps is steady enough to move in, and most rooms reach it
        // within a second. The 3 seconds stay: with a shorter limit the slow rooms were shown while they still stuttered.
        static void ShorterLoadWait(List<AssemblyDefinition> inputs, TypeIndex index, Action<string, int> hit)
        {
            var type = inputs.First(a => a.Name.Name == "Assembly-CSharp").MainModule.GetType("Framework.Managers.LevelManager")
                .NestedTypes.First(t => t.Name.StartsWith("<LoadAndActivateLevel>"));
            var code = type.Methods.First(x => x.Name == "MoveNext").Body.Instructions;
            int at = code.ToList().FindIndex(i => i.OpCode == OpCodes.Ldc_R4 && (float)i.Operand == 50f);
            var limit = at < 0 ? null : code.Skip(at).Take(6).FirstOrDefault(i => i.OpCode == OpCodes.Ldc_R4 && (float)i.Operand == 3f);
            if (limit == null) throw new UpgradeException("the wait for a stable frame rate was not found");
            code[at].OpCode = OpCodes.Call;
            code[at].Operand = type.Module.ImportReference(index.Method("BlasCompat.FpsCap::LoadWait()"));
            hit("load wait at 40 fps, or steady with the cap at 30", 1);

            // The wait lasts longer than on a PC, and enemies would move and attack behind the black screen: the room's
            // clock stands still until it ends. LevelInitializer.Update is where the game sets the clock's speed.
            var game = type.Module; var core = game.GetType("Framework.Managers.Core"); var input = game.GetType("Framework.Managers.InputManager");
            var body = game.GetType("Tools.Level.Layout.LevelInitializer").Methods.First(x => x.Name == "Update").Body;
            var il = body.GetILProcessor(); var set = body.Instructions.First(i => i.OpCode == OpCodes.Call && ((MethodReference)i.Operand).Name == "set_timeScale");
            var get = core.Methods.First(x => x.Name == "get_Input");
            foreach (var i in new[] { il.Create(OpCodes.Call, get), il.Create(OpCodes.Brfalse, set), il.Create(OpCodes.Call, get), il.Create(OpCodes.Ldstr, "BLOCK_UNTIL_FPS_STABLE"),
                il.Create(OpCodes.Callvirt, input.Methods.First(x => x.Name == "HasBlocker")), il.Create(OpCodes.Brfalse, set), il.Create(OpCodes.Pop), il.Create(OpCodes.Ldc_R4, 0f) })
                il.InsertBefore(set, i);
            hit("the room stands still during the load wait", 1);
        }

        // The video options' V-Sync row becomes the frame-rate cap: "off" waits for every second refresh (30 fps) instead of
        // none, which does nothing useful on the Vita. It is applied and saved as before (enableVsync). BlasCompat.FpsCap
        // has the texts. MapMenuWidget is an older copy of the same menu.
        static void FpsCap(List<AssemblyDefinition> inputs, TypeIndex index, Action<string, int> hit)
        {
            var module = inputs.First(a => a.Name.Name == "Assembly-CSharp").MainModule;
            foreach (var name in new[] { "OptionsWidget", "MapMenuWidget" })
            {
                int sets = 0, gets = 0;
                foreach (var m in module.GetType("Gameplay.UI.Others.MenuLogic." + name).Methods.Where(m => m.HasBody))
                    foreach (var i in m.Body.Instructions)
                    {
                        if (i.OpCode != OpCodes.Call || !(i.Operand is MethodReference r) || r.DeclaringType.Name != "QualitySettings") continue;
                        if (r.Name == "set_vSyncCount" && i.Previous.OpCode == OpCodes.Ldc_I4_0) { i.Previous.OpCode = OpCodes.Ldc_I4_2; sets++; }
                        // "count > 0" becomes "count < 2"
                        if (r.Name == "get_vSyncCount" && i.Next.OpCode == OpCodes.Ldc_I4_0 && i.Next.Next.OpCode == OpCodes.Cgt)
                        { i.Next.OpCode = OpCodes.Ldc_I4_2; i.Next.Next.OpCode = OpCodes.Clt; gets++; }
                    }
                if (sets != 3 || gets != 1) throw new UpgradeException($"{name}'s V-Sync option changed ({sets}, {gets})");
                hit("frame-rate cap", sets + gets);
            }

            var type = module.GetType("Gameplay.UI.Others.MenuLogic.OptionsWidget");
            FieldDefinition Field(string n) => type.Fields.First(f => f.Name == n);
            MethodReference Compat(string n) => module.ImportReference(index.Method("BlasCompat.FpsCap::" + n));
            var language = module.ImportReference(inputs.First(a => a.Name.Name == "Assembly-CSharp-firstpass").MainModule
                .GetType("I2.Loc.LocalizationManager").Methods.First(x => x.Name == "get_CurrentLanguageCode"));
            var body = type.Methods.First(x => x.Name == "ShowVideoValues").Body;
            var il = body.GetILProcessor(); var code = body.Instructions;

            // currentVsync ? ENABLED_TEXT : DISABLED_TEXT
            var on = code.First(i => i.Operand is MethodReference r && r.Name == "get_ENABLED_TEXT");
            var off = code.First(i => i.Operand is MethodReference r && r.Name == "get_DISABLED_TEXT");
            on.OpCode = OpCodes.Ldc_I4_1; on.Operand = null; off.OpCode = OpCodes.Ldc_I4_0; off.Operand = null;
            il.InsertAfter(off, il.Create(OpCodes.Call, Compat("Value(System.Boolean)")));
            var value = off.Next; ((Instruction)on.Next).Operand = value;

            var setText = (MethodReference)value.Next.Operand;
            var getText = (MethodReference)on.Previous.Previous.Previous.Previous.Operand;
            var getRow = code.First(i => i.Operand is MethodReference r && r.Name == "get_Item" && r.DeclaringType.FullName.Contains("VIDEO_OPTIONS"));
            if (setText.Name != "set_text" || getText.Name != "GetComponentInChildren") throw new UpgradeException("ShowVideoValues changed");
            var text = setText.DeclaringType.Resolve();
            var align = module.ImportReference(text.Methods.First(x => x.Name == "set_alignment"));
            var getObject = type.Methods.Where(x => x.HasBody).SelectMany(x => x.Body.Instructions).Select(i => i.Operand).OfType<MethodReference>()
                .First(r => r.Name == "get_gameObject" && r.DeclaringType.Name == "Component");
            var end = code.Last();
            if (end.OpCode != OpCodes.Ret) throw new UpgradeException("ShowVideoValues changed");
            // The last instruction is a branch target: it becomes the first of these, and a new ret ends the method.
            end.OpCode = OpCodes.Ldarg_0;
            void Add(Instruction i) => il.Append(i);
            Add(il.Create(OpCodes.Ldfld, Field("vsyncButton"))); Add(il.Create(OpCodes.Callvirt, getObject));
            Add(il.Create(OpCodes.Ldc_I4_1)); Add(il.Create(OpCodes.Callvirt, getText));
            Add(il.Create(OpCodes.Call, language)); Add(il.Create(OpCodes.Call, Compat("Label(System.String)"))); Add(il.Create(OpCodes.Callvirt, setText));
            void Note() {
                Add(il.Create(OpCodes.Ldarg_0)); Add(il.Create(OpCodes.Ldfld, Field("videoElements"))); Add(il.Create(OpCodes.Ldc_I4_0));
                Add(il.Create(OpCodes.Callvirt, (MethodReference)getRow.Operand)); Add(il.Create(OpCodes.Call, Compat("NoteObject(UnityEngine.GameObject)")));
                Add(il.Create(OpCodes.Ldc_I4_1)); Add(il.Create(OpCodes.Callvirt, getText));
            }
            Note(); Add(il.Create(OpCodes.Ldc_I4_4)); Add(il.Create(OpCodes.Callvirt, align));  // MiddleCenter
            Note(); Add(il.Create(OpCodes.Ldarg_0)); Add(il.Create(OpCodes.Ldfld, Field("currentVsync"))); Add(il.Create(OpCodes.Call, language));
            Add(il.Create(OpCodes.Call, Compat("Note(System.Boolean,System.String)"))); Add(il.Create(OpCodes.Callvirt, setText));
            Add(il.Create(OpCodes.Ret));
            hit("frame-rate cap", 1);
        }

        // The enemies' and the player's ground checks cast about a hundred rays a frame with this method. The compat version
        // gives the same answer without an array per ray; it declines (false) when a trigger has to be told of the hit.
        static void QuickRays(List<AssemblyDefinition> inputs, TypeIndex index, Action<string, int> hit)
        {
            var module = inputs.First(a => a.Name.Name == "Assembly-CSharp-firstpass").MainModule;
            var body = module.GetType("CreativeSpore.SmartColliders.SmartCollider2D").Methods.First(x => x.Name == "_GetClosestHitInfo2D").Body;
            var found = body.Variables[0];
            if (found.VariableType.Name != "RaycastHit2D") throw new UpgradeException("_GetClosestHitInfo2D changed");
            var target = index.Method("BlasCompat.Rays::Closest(UnityEngine.Component,UnityEngine.Vector3,UnityEngine.Vector3,System.Single,System.Int32,System.Boolean,UnityEngine.RaycastHit2D&)");
            var il = body.GetILProcessor(); var first = body.Instructions[0];
            void Add(Instruction i) => il.InsertBefore(first, i);
            Add(il.Create(OpCodes.Ldarg_0)); Add(il.Create(OpCodes.Ldarg_1)); Add(il.Create(OpCodes.Ldarg_2)); Add(il.Create(OpCodes.Ldarg_3));
            Add(il.Create(OpCodes.Ldarg_S, body.Method.Parameters[3])); Add(il.Create(OpCodes.Ldarg_S, body.Method.Parameters[4]));
            Add(il.Create(OpCodes.Ldloca_S, found));
            Add(il.Create(OpCodes.Call, module.ImportReference(target)));
            Add(il.Create(OpCodes.Brfalse, first));
            Add(il.Create(OpCodes.Ldloc_0)); Add(il.Create(OpCodes.Ret));
            hit("quick rays", 1);

            // The loops over a side's check points, as one engine call each. Skipped to their end when the compat version did them.
            var core = module.GetType("CreativeSpore.SmartColliders.SmartCollider2D");
            var rect = module.GetType("CreativeSpore.SmartColliders.SmartRectCollider2D");
            void Loop(string method, string helper, params object[] args)
            {
                var b = rect.Methods.First(x => x.Name == method).Body;
                var code = b.Instructions.ToList();
                // "i = 0; goto test" starts the loop; the "blt" after the test ends it.
                int start = code.FindIndex(i => i.OpCode.Code == Code.Br && i.Previous.Previous.OpCode.Code == Code.Ldc_I4_0);
                var test = (Instruction)code[start].Operand;
                int end = code.FindIndex(code.IndexOf(test), i => i.OpCode.Code == Code.Blt);
                if (start < 2 || end < 0 || code[end].Operand != code[start + 1]) throw new UpgradeException(method + " changed");
                var p = b.GetILProcessor(); var from = code[start - 2]; var to = code[end + 1];
                void Put(Instruction i) => p.InsertBefore(from, i);
                Put(p.Create(OpCodes.Ldarg_0)); Put(p.Create(OpCodes.Ldfld, core.Fields.First(f => f.Name == "EnableCollision3D"))); Put(p.Create(OpCodes.Brtrue, from));
                Put(p.Create(OpCodes.Ldarg_0)); Put(p.Create(OpCodes.Ldfld, core.Fields.First(f => f.Name == "EnableCollision2D"))); Put(p.Create(OpCodes.Brfalse, from));
                Put(p.Create(OpCodes.Ldarg_0));
                foreach (var a in args)
                    if (a is string name) Put(p.Create(OpCodes.Ldarg, b.Method.Parameters.First(x => x.Name == name)));
                    else if (a is Instruction i) Put(i);
                    else if ((int)a >= 100) Put(p.Create(OpCodes.Ldloca, b.Variables[(int)a - 100]));
                    else Put(p.Create(OpCodes.Ldloc, b.Variables[(int)a]));
                Put(p.Create(OpCodes.Call, module.ImportReference(index.Method(helper))));
                Put(p.Create(OpCodes.Brtrue, to));
                hit("quick rays", 1);
            }
            string P(string method, int n) => rect.Methods.First(x => x.Name == method).Parameters[n].Name;
            const string V3 = "UnityEngine.Vector3", LM = "UnityEngine.LayerMask", F = "System.Single";
            const string S = "_DoSolveStaticCollisionSide", D = "_DoSolveDynamicCollisionSide";
            const string Points = "System.Collections.Generic.IList`1<UnityEngine.Vector3>", Bools = "System.Collections.Generic.IList`1<System.Boolean>";
            Loop(S, $"BlasCompat.Rays::Side(UnityEngine.Component,{Points},{Bools},{V3},{V3},{LM},{LM},{F},{LM},{F},{F}&,{V3}&,{V3}&,UnityEngine.GameObject&)",
                P(S, 0), P(S, 1), P(S, 2), P(S, 3), P(S, 4), P(S, 5), 1, 6, Instruction.Create(OpCodes.Add), 8,
                Instruction.Create(OpCodes.Ldsfld, rect.Fields.First(f => f.Name == "k_OneSideSlopeNormThreshold")), 100, 102, 103, 104);
            Loop(D, $"BlasCompat.Rays::Moving(UnityEngine.Component,{Points},{V3},{V3},{LM},{F},{F}&,{V3}&,{V3}&)",
                P(D, 0), P(D, 1), P(D, 2), P(D, 4), 1, 100, 102, 103);

            var moveTo = module.ImportReference(index.Method("BlasCompat.Rays::MoveTo(UnityEngine.Transform,UnityEngine.Vector3)"));
            foreach (var name in new[] { "_OnPreCull", "_OnPostRender" })
                foreach (var i in rect.Methods.First(x => x.Name == name).Body.Instructions)
                    if (i.Operand is MethodReference m && m.Name == "set_position") { i.OpCode = OpCodes.Call; i.Operand = moveTo; hit("quick rays", 1); }
        }

        static readonly Dictionary<string, int> Hits = new Dictionary<string, int>();
        static void Hit(string rule, int n = 1) => Hits[rule] = (Hits.TryGetValue(rule, out var v) ? v : 0) + n;

        public static int Run(Options o)
        {
            var table = Table.Load(o.Many("table"));
            var gameDir = o.One("game");
            var outDir = o.One("out");
            var compatFile = o.One("compat");
            // The target's folders. The 5.3 game folder is never searched: inputs are pinned.
            using var resolver = new Resolver(o.Many("search").Append(Path.GetDirectoryName(Path.GetFullPath(compatFile))));
            var compat = AssemblyDefinition.ReadAssembly(compatFile, resolver.Parameters());
            resolver.Pin(compat.Name.Name, compat);

            var inputs = new List<AssemblyDefinition>();
            foreach (var name in table.Inputs)
            {
                var asm = AssemblyDefinition.ReadAssembly(Path.Combine(gameDir, name + ".dll"), resolver.Parameters());
                inputs.Add(asm);
            }
            // 1. Renames.
            foreach (var asm in inputs)
            {
                if (table.Assemblies.TryGetValue(asm.Name.Name, out var to))
                {
                    asm.Name.Name = to;
                    asm.MainModule.Name = to + ".dll";
                    Hit("rename " + to);
                }
            }
            foreach (var asm in inputs)
            {
                resolver.Pin(asm.Name.Name, asm);
                foreach (var r in asm.MainModule.AssemblyReferences)
                    if (table.Assemblies.TryGetValue(r.Name, out var to)) r.Name = to;
            }

            var index = new TypeIndex(resolver, compat);
            var log = new List<string>();
            foreach (var asm in inputs)
            {
                var module = asm.MainModule;
                // 2. Strings, members, types.
                foreach (var (inAsm, from, to) in table.Strings.Where(s => s.In == asm.Name.Name || table.Assemblies.GetValueOrDefault(s.In) == asm.Name.Name))
                    foreach (var m in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
                        foreach (var ins in m.Body.Instructions)
                            if (ins.OpCode == OpCodes.Ldstr && (string)ins.Operand == from) { ins.Operand = to; Hit($"string {from}"); }
                RedirectMembers(module, table, index);
                RetypeFields(module, table, index);
                RetargetTypes(module, table, index);
                // 3. P/Invoke stubs.
                StubPInvokes(module, table, index);
                ThrowBodies(module, table, index);
                AddCalls(module, table, index);
                FactoryBodies(module, table, index);
                foreach (var t in Scan.AllTypes(module))
                    foreach (var p in t.Properties.ToList())
                    {
                        if (!table.RemoveProperties.Contains(t.FullName + "::" + p.Name)) continue;
                        if (p.GetMethod != null) t.Methods.Remove(p.GetMethod);
                        if (p.SetMethod != null) t.Methods.Remove(p.SetMethod);
                        t.Properties.Remove(p);
                        Hit("remove " + t.FullName + "::" + p.Name);
                    }
                if (table.RelaxLayouts.Contains(asm.Name.Name)) RelaxLayouts(module);
            }
            ScaleByDefault(inputs, Hit);
            ShowPlayerInTime(inputs, Hit);
            ShorterLoadWait(inputs, index, Hit);
            FpsCap(inputs, index, Hit);
            QuickRays(inputs, index, Hit);
            if (table.OdinTypes.Count > 0) OdinRoots.Add(inputs, table.OdinTypes, table.GenericRoots, index, resolver, Hit);
            foreach (var asm in inputs)
                if (FixAttributeTypes(asm.MainModule, index) is int moved && moved > 0) Hit("attribute types in " + asm.Name.Name, moved);
            // 4. Scopes (after every assembly's renames and type rules, since they point at each other).
            foreach (var asm in inputs) FixScopes(asm.MainModule, index);

            // Each rule must have matched.
            var missing = new List<string>();
            foreach (var (_, from, _) in table.Strings) if (!Hits.ContainsKey($"string {from}")) missing.Add("string " + from);
            foreach (var (from, _) in table.Members) if (!Hits.ContainsKey("member " + from)) missing.Add("member " + from);
            foreach (var (from, _) in table.Types) if (!Hits.ContainsKey("type " + from)) missing.Add("type " + from);
            foreach (var f in table.Fields) if (!Hits.ContainsKey("field " + f.Field)) missing.Add("field " + f.Field);
            foreach (var m in table.RemoveProperties) if (!Hits.ContainsKey("remove " + m)) missing.Add("remove " + m);
            foreach (var m in table.ThrowMethods) if (!Hits.ContainsKey("throw " + m)) missing.Add("throw " + m);
            foreach (var c in table.Calls) if (!Hits.ContainsKey($"call {c.At} -> {c.To}")) missing.Add("call " + c.At);
            foreach (var f in table.Factories) if (!Hits.ContainsKey($"factory {f.Method}`{f.Arity}")) missing.Add("factory " + f.Method);
            foreach (var mod in table.StubModules) if (!Hits.ContainsKey("stub " + mod)) missing.Add("stub " + mod);
            foreach (var h in Hits.OrderBy(h => h.Key, StringComparer.Ordinal)) Console.WriteLine($"rule {h.Key}: {h.Value}");
            if (missing.Count > 0) throw new UpgradeException("rules that matched nothing (NO MATCH): " + string.Join(", ", missing));

            // 5. The check.
            int problems = 0;
            foreach (var asm in inputs)
            {
                foreach (var p in Scan.Run(asm.MainModule))
                {
                    if (p.Kind == "pinvoke" && table.AllowedModules.Contains(p.Detail)) continue;
                    Console.WriteLine($"{asm.Name.Name}: {p}");
                    problems++;
                }
            }
            if (problems > 0)
            {
                Console.Error.WriteLine($"error: {problems} unresolved, obsolete or native references left (UNRESOLVED)");
                return 1;
            }
            Directory.CreateDirectory(outDir);
            foreach (var asm in inputs)
            {
                var file = Path.Combine(outDir, asm.Name.Name + ".dll");
                using var ms = new MemoryStream();
                asm.Write(ms);
                var bytes = ms.ToArray();
                if (!File.Exists(file) || !File.ReadAllBytes(file).AsSpan().SequenceEqual(bytes)) File.WriteAllBytes(file, bytes);
                Console.WriteLine($"wrote {file} ({bytes.Length} bytes)");
            }
            return 0;
        }

        // ---------------------------------------------------------------- members

        static string Key(MethodReference m)
        {
            var dt = m.DeclaringType.GetElementType().FullName;
            // A call of a generic method is named with its arity: LoadAll`1(System.String).
            var arity = m is GenericInstanceMethod g ? "`" + g.GenericArguments.Count : "";
            return $"{dt}::{m.Name}{arity}({string.Join(",", m.Parameters.Select(p => p.ParameterType.FullName))})";
        }

        static void RedirectMembers(ModuleDefinition module, Table table, TypeIndex index)
        {
            var rules = table.Members.ToDictionary(m => m.From, m => m.To);
            foreach (var method in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
            {
                foreach (var ins in method.Body.Instructions)
                {
                    if (!(ins.Operand is MethodReference mr) || mr is MethodDefinition) continue;
                    var key = Key(mr);
                    if (!rules.TryGetValue(key, out var to)) continue;
                    var target = index.Method(to);
                    var imported = module.ImportReference(target);
                    // A generic method's replacement takes the call's own type arguments.
                    var generic = mr as GenericInstanceMethod;
                    if (target.GenericParameters.Count != (generic?.GenericArguments.Count ?? 0))
                        throw new UpgradeException($"{key} -> {to}: type argument count");
                    if (generic != null)
                    {
                        var instance = new GenericInstanceMethod(imported);
                        foreach (var a in generic.GenericArguments) instance.GenericArguments.Add(a);
                        imported = instance;
                    }
                    // A construction becomes a static factory's call.
                    if (ins.OpCode.Code == Code.Newobj)
                    {
                        if (target.HasThis || target.Parameters.Count != mr.Parameters.Count || target.ReturnType.FullName != mr.DeclaringType.FullName)
                            throw new UpgradeException($"{key} -> {to}: not a factory for it");
                        ins.OpCode = OpCodes.Call;
                    }
                    // An instance call that becomes a static one keeps its stack: `this` is the first argument.
                    else if (mr.HasThis && !target.HasThis)
                    {
                        if (target.Parameters.Count != mr.Parameters.Count + 1) throw new UpgradeException($"{key} -> {to}: parameter count");
                        ins.OpCode = OpCodes.Call;
                    }
                    else if (target.Parameters.Count != mr.Parameters.Count) throw new UpgradeException($"{key} -> {to}: parameter count");
                    ins.Operand = imported;
                    Hit("member " + key);
                }
            }
        }

        // ---------------------------------------------------------------- fields

        // A field whose type changed in the target (UIVertex.uv0: Vector2 -> Vector4). Each ldfld reads the new type and
        // converts back through `read`; each stfld converts through `write` first. An address of the field (ldflda,
        // ldsflda) can't be converted, so it stops the pass.
        static void RetypeFields(ModuleDefinition module, Table table, TypeIndex index)
        {
            if (table.Fields.Count == 0) return;
            var rules = table.Fields.ToDictionary(f => f.Field);
            foreach (var method in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
            {
                var il = method.Body.GetILProcessor();
                bool changed = false;
                foreach (var ins in method.Body.Instructions.ToList())
                {
                    if (!(ins.Operand is FieldReference fr) || fr is FieldDefinition) continue;
                    var key = $"{fr.DeclaringType.FullName}::{fr.Name}";
                    if (!rules.TryGetValue(key, out var rule)) continue;
                    if (ins.OpCode != OpCodes.Ldfld && ins.OpCode != OpCodes.Stfld)
                        throw new UpgradeException($"{method.FullName}: {ins.OpCode} of {key} can't be retyped");
                    var retyped = new FieldReference(fr.Name, module.ImportReference(index.Type(rule.To)), fr.DeclaringType);
                    if (ins.OpCode == OpCodes.Ldfld)
                    {
                        ins.Operand = retyped;
                        il.InsertAfter(ins, il.Create(OpCodes.Call, module.ImportReference(index.Method(rule.Read))));
                    }
                    else
                    {
                        // The stfld becomes the conversion and a new stfld follows, so a branch to it still converts.
                        ins.OpCode = OpCodes.Call;
                        ins.Operand = module.ImportReference(index.Method(rule.Write));
                        il.InsertAfter(ins, il.Create(OpCodes.Stfld, retyped));
                    }
                    changed = true;
                    Hit("field " + key);
                }
                if (changed) WidenBranches(method.Body);
            }
        }

        // Inserted instructions can put a short branch's target out of its range: every short branch becomes long.
        static void WidenBranches(MethodBody body)
        {
            foreach (var ins in body.Instructions)
            {
                if (ins.OpCode.OperandType != OperandType.ShortInlineBrTarget) continue;
                ins.OpCode = ins.OpCode.Code switch
                {
                    Code.Br_S => OpCodes.Br, Code.Brfalse_S => OpCodes.Brfalse, Code.Brtrue_S => OpCodes.Brtrue,
                    Code.Beq_S => OpCodes.Beq, Code.Bge_S => OpCodes.Bge, Code.Bgt_S => OpCodes.Bgt, Code.Ble_S => OpCodes.Ble,
                    Code.Blt_S => OpCodes.Blt, Code.Bne_Un_S => OpCodes.Bne_Un, Code.Bge_Un_S => OpCodes.Bge_Un,
                    Code.Bgt_Un_S => OpCodes.Bgt_Un, Code.Ble_Un_S => OpCodes.Ble_Un, Code.Blt_Un_S => OpCodes.Blt_Un,
                    Code.Leave_S => OpCodes.Leave, _ => throw new UpgradeException($"short branch {ins.OpCode}"),
                };
            }
        }

        // ---------------------------------------------------------------- types

        static void RetargetTypes(ModuleDefinition module, Table table, TypeIndex index)
        {
            var rules = table.Types.ToDictionary(t => t.From, t => t.To);
            foreach (var tr in module.GetTypeReferences().ToList())
            {
                if (tr.DeclaringType != null || !rules.TryGetValue(tr.FullName, out var to)) continue;
                var from = tr.FullName;
                var def = index.Type(to);
                tr.Namespace = def.Namespace;
                tr.Name = def.Name;
                tr.Scope = Scope(module, def.Module.Assembly);
                tr.IsValueType = def.IsValueType;
                Hit("type " + from);
            }
        }

        // ---------------------------------------------------------------- P/Invokes

        // Struct layouts written for native libraries this port doesn't call (Steam's packed callbacks) or with a Size
        // smaller than the fields: C++ can't represent them, so they go back to the runtime's own layout. Unions
        // (fields that share an offset) and fixed buffers (Size over one field) keep theirs.
        static void RelaxLayouts(ModuleDefinition module)
        {
            foreach (var t in Scan.AllTypes(module))
            {
                if (!t.HasLayoutInfo || t.IsAutoLayout) continue;
                var fields = t.Fields.Where(f => !f.IsStatic).ToList();
                if (fields.Count == 0) continue;
                if (t.IsExplicitLayout)
                {
                    if (fields.Select(f => f.Offset).Distinct().Count() != fields.Count) continue;
                    t.IsExplicitLayout = false;
                    t.IsSequentialLayout = true;
                    foreach (var f in fields) f.Offset = -1;
                }
                else if (fields.Count == 1 && t.ClassSize > 1) continue;
                t.PackingSize = 0;
                t.ClassSize = 0;
                Hit("layout relaxed in " + module.Assembly.Name.Name);
            }
        }

        static void ThrowBodies(ModuleDefinition module, Table table, TypeIndex index)
        {
            foreach (var m in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
            {
                var name = m.DeclaringType.FullName + "::" + m.Name;
                if (!table.ThrowMethods.Contains(name)) continue;
                var ctor = index.Type("System.NotSupportedException").Methods.First(x => x.IsConstructor && x.Parameters.Count == 1);
                m.Body = new MethodBody(m);
                var il = m.Body.GetILProcessor();
                il.Emit(OpCodes.Ldstr, name + " is not available in this port");
                il.Emit(OpCodes.Newobj, module.ImportReference(ctor));
                il.Emit(OpCodes.Throw);
                Hit("throw " + name);
            }
        }

        static void AddCalls(ModuleDefinition module, Table table, TypeIndex index)
        {
            foreach (var c in table.Calls)
                foreach (var m in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody && Key(m) == c.At))
                {
                    var target = index.Method(c.To);
                    if (target.HasThis || target.Parameters.Count != c.Args.Count || target.ReturnType.MetadataType != MetadataType.Void)
                        throw new UpgradeException($"call {c.At} -> {c.To}: not a static void method of {c.Args.Count} arguments");
                    var il = m.Body.GetILProcessor();
                    var added = new List<Instruction>();
                    var call = il.Create(OpCodes.Call, module.ImportReference(target));
                    if (c.After < 0)
                    {
                        foreach (var a in c.Args) added.Add(il.Create(OpCodes.Ldarg, m.Parameters[int.Parse(a)]));
                        added.Add(call);
                        var first = m.Body.Instructions[0];
                        foreach (var ins in added) il.InsertBefore(first, ins);
                    }
                    else
                    {
                        var local = m.Body.Variables[c.After];
                        var stores = m.Body.Instructions.Where(i => i.OpCode.Code switch
                        {
                            Code.Stloc_0 => c.After == 0, Code.Stloc_1 => c.After == 1, Code.Stloc_2 => c.After == 2, Code.Stloc_3 => c.After == 3,
                            Code.Stloc or Code.Stloc_S => i.Operand == local, _ => false,
                        }).ToList();
                        if (stores.Count != 1) throw new UpgradeException($"call {c.At}: {stores.Count} stores to local {c.After}, not one");
                        var type = local.VariableType.Resolve();
                        foreach (var a in c.Args)
                        {
                            added.Add(il.Create(OpCodes.Ldloc, local));
                            added.Add(il.Create(OpCodes.Ldfld, module.ImportReference(type.Fields.Single(f => f.Name == a))));
                        }
                        added.Add(call);
                        var at = stores[0];
                        foreach (var ins in added) { il.InsertAfter(at, ins); at = ins; }
                    }
                    WidenBranches(m.Body);
                    Hit($"call {c.At} -> {c.To}");
                }
        }

        // return new D(new Holder(arg).Invoke), the holder taking the method's own generic parameters.
        static void FactoryBodies(ModuleDefinition module, Table table, TypeIndex index)
        {
            foreach (var m in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
            {
                foreach (var f in table.Factories.Where(f => f.Arity == m.GenericParameters.Count && f.Method == Key(m)))
                {
                    var def = index.Type(f.Holder);
                    TypeReference holder = module.ImportReference(def);
                    if (f.Arity > 0)
                    {
                        var g = new GenericInstanceType(holder);
                        foreach (var p in m.GenericParameters) g.GenericArguments.Add(p);
                        holder = g;
                    }
                    MethodReference On(string name)
                    {
                        var d = def.Methods.Single(x => x.Name == name);
                        var r = new MethodReference(name, module.ImportReference(d.ReturnType), holder) { HasThis = true };
                        foreach (var p in d.Parameters)
                            r.Parameters.Add(new ParameterDefinition(p.ParameterType is GenericParameter gp ? holder.GetElementType().GenericParameters[gp.Position] : module.ImportReference(p.ParameterType)));
                        return r;
                    }
                    var ctor = new MethodReference(".ctor", module.TypeSystem.Void, m.ReturnType) { HasThis = true };
                    ctor.Parameters.Add(new ParameterDefinition(module.TypeSystem.Object));
                    ctor.Parameters.Add(new ParameterDefinition(module.TypeSystem.IntPtr));
                    m.Body = new MethodBody(m);
                    var il = m.Body.GetILProcessor();
                    il.Emit(OpCodes.Ldarg, m.Parameters[f.Arg]);
                    il.Emit(OpCodes.Newobj, On(".ctor"));
                    il.Emit(OpCodes.Ldftn, On("Invoke"));
                    il.Emit(OpCodes.Newobj, ctor);
                    il.Emit(OpCodes.Ret);
                    Hit($"factory {f.Method}`{f.Arity}");
                }
            }
        }

        // A redirected P/Invoke calls the compat method of its entry point's name whose parameters are its own, converted
        // so that the compat code needs none of the declaring assembly's types: an enum by value -> its underlying type;
        // a ref/out of anything but a primitive or IntPtr, and a struct by value -> its address as IntPtr; a delegate ->
        // System.Delegate. The return: an enum -> its underlying type. No such method: the P/Invoke is stubbed.
        static TypeReference RedirectType(ModuleDefinition module, TypeReference t, out int how)
        {
            how = 0;
            if (t is ByReferenceType br)
            {
                var e = br.ElementType;
                if (e.IsPrimitive || e.FullName == "System.IntPtr") return t;
                how = 1; return module.TypeSystem.IntPtr;
            }
            var d = t.IsGenericParameter ? null : SafeResolve(t);
            if (d != null && d.IsEnum) return d.Fields.First(f => !f.IsStatic && f.Name == "value__").FieldType;
            if (t.IsValueType && !t.IsPrimitive && t.FullName != "System.IntPtr" && d != null && !d.IsEnum) { how = 2; return module.TypeSystem.IntPtr; }
            if (d != null && d.BaseType != null && d.BaseType.FullName == "System.MulticastDelegate")
                return module.ImportReference(Idx.Type("System.Delegate"));
            return t;
        }

        static TypeDefinition SafeResolve(TypeReference t) { try { return t.Resolve(); } catch { return null; } }

        static bool IsDelegate(TypeReference t)
        {
            var d = t.IsGenericParameter || t is ByReferenceType ? null : SafeResolve(t);
            return d != null && d.BaseType != null && d.BaseType.FullName == "System.MulticastDelegate";
        }

        // A delegate argument comes with an invoker the compat code can call without the delegate's type: a static method
        // added next to the P/Invoke, (Delegate, the delegate's parameters converted as above) -> its converted return,
        // passed as a Func<...> (Action<...> for void). A struct parameter arrives as its address.
        static Instruction[] Invoker(ModuleDefinition module, TypeDefinition owner, TypeReference delegateType, out TypeReference funcType)
        {
            var invoke = SafeResolve(delegateType).Methods.First(x => x.Name == "Invoke");
            var args = new List<TypeReference> { module.ImportReference(Idx.Type("System.Delegate")) };
            var kinds = new List<int>();
            foreach (var p in invoke.Parameters) { args.Add(RedirectType(module, p.ParameterType, out var how)); kinds.Add(how); }
            bool isVoid = invoke.ReturnType.MetadataType == MetadataType.Void;
            var ret = isVoid ? module.TypeSystem.Void : RedirectType(module, invoke.ReturnType, out _);
            var name = "__invoke_" + delegateType.Name;
            var helper = owner.Methods.FirstOrDefault(x => x.Name == name);
            if (helper == null)
            {
                helper = new MethodDefinition(name, MethodAttributes.Private | MethodAttributes.Static | MethodAttributes.HideBySig, ret);
                foreach (var a in args) helper.Parameters.Add(new ParameterDefinition(a));
                var hil = helper.Body.GetILProcessor();
                hil.Emit(OpCodes.Ldarg_0);
                hil.Emit(OpCodes.Castclass, module.ImportReference(delegateType));
                for (int i = 0; i < invoke.Parameters.Count; i++)
                {
                    hil.Emit(OpCodes.Ldarg, helper.Parameters[i + 1]);
                    if (kinds[i] == 2) hil.Emit(OpCodes.Ldobj, module.ImportReference(invoke.Parameters[i].ParameterType));
                }
                hil.Emit(OpCodes.Callvirt, module.ImportReference(invoke));
                hil.Emit(OpCodes.Ret);
                owner.Methods.Add(helper);
            }
            var generic = isVoid ? module.ImportReference(Idx.Type("System.Action`" + args.Count)) : module.ImportReference(Idx.Type("System.Func`" + (args.Count + 1)));
            var inst = new GenericInstanceType(generic);
            foreach (var a in args) inst.GenericArguments.Add(a);
            if (!isVoid) inst.GenericArguments.Add(ret);
            funcType = inst;
            var ctor = new MethodReference(".ctor", module.TypeSystem.Void, inst) { HasThis = true };
            ctor.Parameters.Add(new ParameterDefinition(module.TypeSystem.Object));
            ctor.Parameters.Add(new ParameterDefinition(module.TypeSystem.IntPtr));
            return new[] { Instruction.Create(OpCodes.Ldnull), Instruction.Create(OpCodes.Ldftn, helper), Instruction.Create(OpCodes.Newobj, ctor) };
        }

        static bool Redirect(ModuleDefinition module, MethodDefinition m, TypeDefinition shim, string entry)
        {
            var kinds = new List<int>();
            var names = new List<string>();
            var invokers = new Dictionary<int, Instruction[]>();
            for (int i = 0; i < m.Parameters.Count; i++)
            {
                var p = m.Parameters[i];
                names.Add(RedirectType(module, p.ParameterType, out var how).FullName); kinds.Add(how);
                if (IsDelegate(p.ParameterType))
                {
                    invokers[i] = Invoker(module, m.DeclaringType, p.ParameterType, out var funcType);
                    names.Add(funcType.FullName);
                }
            }
            var ret = RedirectType(module, m.ReturnType, out _).FullName;
            var target = shim.Methods.FirstOrDefault(x => x.IsStatic && x.Name == entry && x.ReturnType.FullName == ret
                && x.Parameters.Select(q => q.ParameterType.FullName).SequenceEqual(names));
            if (target == null) return false;
            var body = new MethodBody(m);
            var il = body.GetILProcessor();
            for (int i = 0; i < m.Parameters.Count; i++)
            {
                il.Emit(kinds[i] == 2 ? OpCodes.Ldarga : OpCodes.Ldarg, m.Parameters[i]);
                if (kinds[i] != 0) il.Emit(OpCodes.Conv_U);
                if (invokers.TryGetValue(i, out var made)) foreach (var x in made) il.Append(x);
            }
            il.Emit(OpCodes.Call, module.ImportReference(target));
            il.Emit(OpCodes.Ret);
            m.Body = body;
            return true;
        }

        static TypeIndex Idx;

        static void StubPInvokes(ModuleDefinition module, Table table, TypeIndex index)
        {
            Idx = index;
            foreach (var type in Scan.AllTypes(module))
            {
                foreach (var m in type.Methods.ToList())
                {
                    if (!m.IsPInvokeImpl || m.PInvokeInfo == null) continue;
                    var mod = m.PInvokeInfo.Module.Name;
                    if (table.Redirects.TryGetValue(mod, out var shimName))
                    {
                        var entry = string.IsNullOrEmpty(m.PInvokeInfo.EntryPoint) ? m.Name : m.PInvokeInfo.EntryPoint;
                        var info = m.PInvokeInfo;
                        m.PInvokeInfo = null;
                        m.IsPInvokeImpl = false;
                        m.IsPreserveSig = false;
                        m.ImplAttributes = MethodImplAttributes.IL | MethodImplAttributes.Managed;
                        if (Redirect(module, m, index.Type(shimName), entry)) { Hit("redirect " + mod); continue; }
                        m.PInvokeInfo = info; // stubbed below
                        m.IsPInvokeImpl = true;
                        Hit("unshimmed " + mod);
                        Console.Error.WriteLine("unshimmed " + entry);
                    }
                    bool byModule = table.StubModules.Contains(mod) || table.Redirects.ContainsKey(mod);
                    if (!byModule && !table.StubTypes.Contains(type.FullName)) continue;
                    // Cecil's PInvokeInfo setter sets IsPInvokeImpl, so the info goes first. In the other order the
                    // method stayed a P/Invoke, and Cecil wrote it without the new body.
                    m.PInvokeInfo = null;
                    m.IsPInvokeImpl = false;
                    m.IsPreserveSig = false;
                    m.ImplAttributes = MethodImplAttributes.IL | MethodImplAttributes.Managed;
                    var body = new MethodBody(m);
                    var il = body.GetILProcessor();
                    // Out and ref arguments get their type's default, as a call that failed would leave them.
                    foreach (var p in m.Parameters)
                    {
                        if (!(p.ParameterType is ByReferenceType br)) continue;
                        il.Emit(OpCodes.Ldarg, p);
                        il.Emit(OpCodes.Initobj, br.ElementType);
                    }
                    if (m.ReturnType.MetadataType != MetadataType.Void)
                    {
                        var v = new VariableDefinition(m.ReturnType);
                        body.Variables.Add(v);
                        body.InitLocals = true;
                        il.Emit(OpCodes.Ldloca, v);
                        il.Emit(OpCodes.Initobj, m.ReturnType);
                        il.Emit(OpCodes.Ldloc, v);
                    }
                    il.Emit(OpCodes.Ret);
                    m.Body = body;
                    Hit("stub " + (byModule ? mod : type.FullName));
                    if (byModule && table.StubTypes.Contains(type.FullName)) Hit("stub " + type.FullName);
                }
            }
            // The module references nothing uses any more.
            var used = new HashSet<ModuleReference>(Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.PInvokeInfo != null).Select(m => m.PInvokeInfo.Module));
            foreach (var mr in module.ModuleReferences.ToList()) if (!used.Contains(mr)) module.ModuleReferences.Remove(mr);
        }

        // ---------------------------------------------------------------- scopes

        static AssemblyNameReference Scope(ModuleDefinition module, AssemblyDefinition target)
        {
            var name = target.Name;
            var existing = module.AssemblyReferences.FirstOrDefault(r => r.Name == name.Name);
            if (existing != null)
            {
                var token = name.PublicKeyToken;
                existing.Version = name.Version;
                existing.PublicKey = null; // (resets the token: set it after)
                existing.HasPublicKey = false;
                existing.PublicKeyToken = token;
                existing.Culture = name.Culture;
                return existing;
            }
            var r = new AssemblyNameReference(name.Name, name.Version) { PublicKeyToken = name.PublicKeyToken, Culture = name.Culture };
            module.AssemblyReferences.Add(r);
            return r;
        }

        // Types named as attribute arguments ([RequireComponent(typeof(CanvasRenderer))]) are stored as text with their
        // assembly's name, outside the module's type references, so FixScopes misses them. Returns how many moved.
        static int FixAttributeTypes(ModuleDefinition module, TypeIndex index)
        {
            int moved = 0;
            void Fix(CustomAttributeArgument arg)
            {
                if (arg.Value is CustomAttributeArgument boxed) Fix(boxed);
                else if (arg.Value is CustomAttributeArgument[] many) foreach (var a in many) Fix(a);
                else if (arg.Value is TypeReference t) FixType(t);
            }
            void FixType(TypeReference t)
            {
                if (t is GenericInstanceType g) foreach (var a in g.GenericArguments) FixType(a);
                while (t is TypeSpecification ts) t = ts.ElementType;
                while (t.DeclaringType != null) t = t.DeclaringType;
                if (t is TypeDefinition || t is GenericParameter) return;
                TypeDefinition def = null;
                try { def = t.Resolve(); } catch (AssemblyResolutionException) { }
                if (def == null) def = index.Find(t.FullName);
                if (def == null) { Console.WriteLine($"  attribute type not in the target: {t.FullName}, {t.Scope}"); return; }
                var asm = def.Module.Assembly;
                if (t.Scope.Name == asm.Name.Name) return;
                t.Scope = asm == module.Assembly ? (IMetadataScope)module : Scope(module, asm);
                moved++;
            }
            void Attributes(ICustomAttributeProvider p)
            {
                if (!p.HasCustomAttributes) return;
                foreach (var a in p.CustomAttributes)
                {
                    foreach (var x in a.ConstructorArguments) Fix(x);
                    foreach (var x in a.Fields.Concat(a.Properties)) Fix(x.Argument);
                }
            }
            Attributes(module.Assembly);
            Attributes(module);
            foreach (var t in Scan.AllTypes(module))
            {
                Attributes(t);
                foreach (var f in t.Fields) Attributes(f);
                foreach (var x in t.Properties) Attributes(x);
                foreach (var x in t.Events) Attributes(x);
                foreach (var m in t.Methods)
                {
                    Attributes(m);
                    Attributes(m.MethodReturnType);
                    foreach (var x in m.Parameters) Attributes(x);
                }
            }
            return moved;
        }

        static void FixScopes(ModuleDefinition module, TypeIndex index)
        {
            foreach (var tr in module.GetTypeReferences().ToList())
            {
                if (tr.DeclaringType != null) continue; // nested: follows its declaring type
                TypeDefinition def = null;
                try { def = tr.Resolve(); } catch (AssemblyResolutionException) { }
                if (def == null) def = index.Find(tr.FullName); // moved to another module since 2017.4
                if (def == null) continue; // left for the check to report
                var asm = def.Module.Assembly;
                if (asm == module.Assembly) continue;
                tr.Scope = Scope(module, asm);
            }
            // One reference per assembly: an import may have added a second one under the target's full name.
            foreach (var tr in module.GetTypeReferences())
            {
                if (tr.DeclaringType != null || !(tr.Scope is AssemblyNameReference a)) continue;
                var canonical = module.AssemblyReferences.First(r => r.Name == a.Name);
                if (canonical != a) tr.Scope = canonical;
            }
            // Used: the scopes of the module's type references, and of the types that instructions name. A reference a rule
            // imported (MrbCompat.Ugui53::UvWrite) isn't among the type references read from the file, so without the
            // second part its assembly reference would go and the call would point nowhere.
            static AssemblyNameReference Root(TypeReference t)
            {
                while (t is TypeSpecification ts) t = ts.ElementType;
                while (t?.DeclaringType != null) t = t.DeclaringType;
                return t?.Scope as AssemblyNameReference;
            }
            var used = new HashSet<AssemblyNameReference>(module.GetTypeReferences().Select(Root).Where(n => n != null));
            foreach (var m in Scan.AllTypes(module).SelectMany(t => t.Methods).Where(m => m.HasBody))
                foreach (var ins in m.Body.Instructions)
                {
                    var owner = ins.Operand switch
                    {
                        MemberReference mr when !(mr is TypeReference) => mr.DeclaringType,
                        TypeReference tr => tr,
                        _ => null,
                    };
                    var root = owner != null ? Root(owner) : null;
                    if (root != null) used.Add(root);
                }
            foreach (var r in module.AssemblyReferences.ToList())
                if (!used.Contains(r)) module.AssemblyReferences.Remove(r);
        }
    }

    // Types and methods of the target by name ("UnityEngine.Texture", "MrbCompat.Movies::Play(UnityEngine.Texture)").
    sealed class TypeIndex
    {
        readonly Resolver resolver;
        readonly AssemblyDefinition compat;
        readonly Dictionary<string, TypeDefinition> cache = new Dictionary<string, TypeDefinition>();
        static readonly string[] Candidates =
        {
            "UnityEngine.CoreModule", "UnityEngine.AudioModule", "UnityEngine.IMGUIModule", "UnityEngine.TextRenderingModule",
            "UnityEngine.VideoModule", "UnityEngine.ParticleSystemModule", "UnityEngine.Physics2DModule", "UnityEngine.AnimationModule",
            "UnityEngine.UI", "UnityEngine.PhysicsModule", "UnityEngine.DirectorModule", "mscorlib", "System", "System.Core", "netstandard",
        };

        public TypeIndex(Resolver resolver, AssemblyDefinition compat) { this.resolver = resolver; this.compat = compat; }

        public TypeDefinition Type(string fullName)
        {
            if (cache.TryGetValue(fullName, out var t)) return t;
            t = compat.MainModule.GetType(fullName);
            foreach (var name in Candidates)
            {
                if (t != null) break;
                var asm = resolver.Resolve(new AssemblyNameReference(name, null));
                t = asm?.MainModule.GetType(fullName);
            }
            if (t == null) throw new UpgradeException($"type {fullName} not found in the target");
            return cache[fullName] = t;
        }

        Dictionary<string, TypeDefinition> everywhere;

        // A public top-level type of any target assembly, or null.
        public TypeDefinition Find(string fullName)
        {
            if (everywhere == null)
            {
                everywhere = new Dictionary<string, TypeDefinition>();
                foreach (var file in resolver.Folders.SelectMany(d => Directory.GetFiles(d, "*.dll")).OrderBy(f => f, StringComparer.Ordinal))
                {
                    var name = Path.GetFileNameWithoutExtension(file);
                    if (!name.StartsWith("UnityEngine") && name != "netstandard") continue;
                    foreach (var t in resolver.Resolve(new AssemblyNameReference(name, null)).MainModule.Types)
                        if (t.IsPublic) everywhere.TryAdd(t.FullName, t);
                }
            }
            return everywhere.TryGetValue(fullName, out var def) ? def : null;
        }

        public MethodDefinition Method(string spec)
        {
            int sep = spec.IndexOf("::", StringComparison.Ordinal);
            var type = Type(spec.Substring(0, sep));
            var rest = spec.Substring(sep + 2);
            var name = rest.Substring(0, rest.IndexOf('('));
            var ps = rest.Substring(name.Length + 1).TrimEnd(')');
            var want = ps.Length == 0 ? new string[0] : ps.Split(',');
            var m = type.Methods.FirstOrDefault(x => x.Name == name && x.Parameters.Select(p => p.ParameterType.FullName).SequenceEqual(want));
            if (m == null) throw new UpgradeException($"method {spec} not found in the target");
            return m;
        }

    }
}
