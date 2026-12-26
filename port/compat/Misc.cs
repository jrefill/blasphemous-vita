using System;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using UnityEngine;

namespace BlasCompat
{
    // Base of Odin's SerializedNetworkBehaviour, which nothing in the game uses.
    public class NetworkBehaviour : MonoBehaviour { }

    public static class Misc
    {
        // NewMapManager loads its map assets again on every reset (the title screen, a new or loaded game) and copies what
        // it needs out of them. Nothing holds them in between, so each time Odin parses them anew: seconds on the Vita.
        static readonly Dictionary<string, UnityEngine.Object[]> kept = new Dictionary<string, UnityEngine.Object[]>();
        public static T[] LoadAll<T>(string path) where T : UnityEngine.Object
        {
            if (path != "New Maps/") return Resources.LoadAll<T>(path);
            if (kept.TryGetValue(path, out var found) && found is T[] maps) return maps;
            maps = Resources.LoadAll<T>(path);
            kept[path] = maps;
            return maps;
        }

        // Members .NET's AOT runtime (dn2cpp) has no mapping for.
        // FMOD's wrapper writes struct sizes for its native library, whose calls are all stubs here.
        public static bool CanEmit() => false; // Odin: take the reflection path, never generate code
        public static bool IsSerializable(Type t) => true; // Odin asks before reading data the game itself wrote
        // dn2cpp's Enum.GetValues(Type) returns object[]; Rewired casts the result to the enum's own array type.
        public static Array GetEnumValues(Type t) => t.GetEnumValues();
        // Odin reads Object.m_CachedPtr through generated code; Unity's own null test asks the same thing.
        public static bool SafeIsUnityNull(UnityEngine.Object o) => o == null;

        // dn2cpp answers AppDomain.GetAssemblies() with an empty array. NodeCanvas, FullSerializer and Odin search the
        // list for the types their data names: the game's own assemblies, then the engine's that hold such types.
        static readonly string[] AssemblyNames = {
            "Assembly-CSharp", "Assembly-CSharp-firstpass", "ConditionalExpression", "DOTween", "DOTween43", "DOTween46", "DOTween50",
            "PlayMaker", "Rewired_Core", "Rewired_Windows_Lib", "Sirenix.OdinInspector.Attributes", "Sirenix.Serialization.Config",
            "Sirenix.Serialization", "Sirenix.Utilities", "TextMeshPro-2017.3-Runtime", "UnityEngine.UI", "UnityEngine.Timeline",
            "UnityEngine.CoreModule", "UnityEngine.Physics2DModule", "UnityEngine.AnimationModule", "UnityEngine.AudioModule",
            "UnityEngine.ParticleSystemModule", "UnityEngine.UIModule", "UnityEngine.TextRenderingModule", "UnityEngine.PhysicsModule",
            "System.Private.CoreLib" };
        static Assembly[] assemblies;
        public static Assembly[] GetAssemblies(AppDomain d)
        {
            if (assemblies == null)
            {
                var found = new List<Assembly>();
                foreach (var n in AssemblyNames)
                {
                    try { var a = Assembly.Load(n); if (a != null) found.Add(a); }
                    catch (Exception e) { Debug.LogWarning("[compat] no assembly " + n + ": " + e.Message); }
                }
                assemblies = found.ToArray();
            }
            return (Assembly[])assemblies.Clone();
        }

        // Members only the game's PlayMaker data names (a scan of the scenes for SetProperty/GetProperty targets): the
        // ahead-of-time compiler leaves out the bodies nothing calls. The lifts turn their BoxColliders on this way, and
        // without the setter the rest of the state's actions never ran. Never called.
        public static object[] PlayMakerRoots(Animator a, BoxCollider b, BoxCollider2D b2, PolygonCollider2D p2, GameObject g, SpriteRenderer s, TextMesh t, Transform x)
        {
            a.enabled = b.enabled = b2.enabled = p2.enabled = s.enabled = s.flipX = s.flipY = true;
            b2.size = b2.size; g.tag = g.tag; g.active = g.active; s.color = s.color; s.sortingLayerName = s.sortingLayerName;
            s.sortingOrder = s.sortingOrder; s.sprite = s.sprite; t.color = t.color; x.localPosition = x.localPosition;
            return new object[] { a.enabled, b.enabled, b2.enabled, p2.enabled, s.enabled, s.flipX, s.flipY };
        }

        // Odin scans every type of every assembly for its own formatters. The engine's and .NET's hold none, and
        // dn2cpp has no constructor data for most of their types.
        public static Type[] GetTypes(Assembly a)
        {
            var n = a.GetName().Name;
            bool library = n.StartsWith("System") || n.StartsWith("UnityEngine.") && n.EndsWith("Module");
            return library ? new Type[0] : a.GetTypes();
        }

        // Odin's last resort for a type name Type.GetType doesn't know: a lookup over every type of every assembly.
        public static Type FindType(string name)
        {
            if (string.IsNullOrEmpty(name)) return null;
            if (name.IndexOf(',') < 0)
                foreach (var a in GetAssemblies(AppDomain.CurrentDomain))
                {
                    var t = a.GetType(name, false);
                    if (t != null) return t;
                }
            Debug.LogWarning("[compat] no type " + name);
            return null;
        }

        static readonly HashSet<Type> noConstructors = new HashSet<Type>();
        public static ConstructorInfo GetConstructor(Type t, Type[] args)
        {
            try { return t.GetConstructor(args); }
            catch (PlatformNotSupportedException)
            {
                if (noConstructors.Add(t)) Debug.LogWarning("[compat] no constructor data for " + t);
                return null;
            }
        }

        // Odin's binary strings: one byte a character, or UTF-16 LE. Its own versions pin the string and write into it.
        public static string StringFromBytes(byte[] buffer, int charLength, bool needs16BitSupport)
        {
            if (buffer.Length < (needs16BitSupport ? charLength * 2 : charLength))
                throw new ArgumentException("Buffer is not large enough to contain the given string.");
            var c = new char[charLength];
            for (int i = 0; i < charLength; i++)
                c[i] = needs16BitSupport ? (char)(buffer[i * 2] | buffer[i * 2 + 1] << 8) : (char)buffer[i];
            return new string(c);
        }

        public static int StringToBytes(byte[] buffer, string value, bool needs16BitSupport)
        {
            int n = needs16BitSupport ? value.Length * 2 : value.Length;
            if (buffer.Length < n) throw new ArgumentException("Buffer is not large enough to contain the given string.");
            for (int i = 0; i < value.Length; i++)
            {
                if (!needs16BitSupport) { buffer[i] = (byte)value[i]; continue; }
                buffer[i * 2] = (byte)value[i];
                buffer[i * 2 + 1] = (byte)(value[i] >> 8);
            }
            return n;
        }

        // A TextGenerator's capacity is room for 432 bytes of UIVertex a character in a list of its own, which Text never
        // reads (TextVerts): 58 MiB for the credits. The capacity is only a hint, so none is asked for.
        public static TextGenerator NewTextGenerator() => new TextGenerator(0);
        public static TextGenerator NewTextGenerator(int capacity) => new TextGenerator(0);

        // Unity 2017's text generator ended its vertices with a quad for the terminator, and 2017's Text drops the last
        // four. Unity 6's doesn't, so Text lost its last character and threw on an empty string. Main thread only.
        static readonly List<UIVertex> textVerts = new List<UIVertex>();
        public static IList<UIVertex> TextVerts(TextGenerator g)
        {
            g.GetVertices(textVerts);
            var last = textVerts.Count > 0 ? textVerts[textVerts.Count - 1] : default(UIVertex);
            for (int i = 0; i < 4; i++) textVerts.Add(last);
            return textVerts;
        }

        public static int SizeOf(object o) => 0;
        public static Type GetTypeOfType(Type t) => ((object)t).GetType();
        public static bool IsRightToLeft(System.Globalization.TextInfo t) => false;
        public static Type[] GetExportedTypes(Assembly a) => Array.FindAll(a.GetTypes(), t => t.IsVisible);
        public static AssemblyName[] GetReferencedAssemblies(Assembly a) => new AssemblyName[0];
        public static bool GetReflectionOnly(Assembly a) => false;
        public static MovieTexture GetMovieTexture(WWW www) => null;
        // Odin's run-time code generation. Ahead-of-time builds have none; Odin must take its reflection path.
        public static AssemblyBuilder DefineDynamicAssembly(AppDomain d, AssemblyName n, AssemblyBuilderAccess a)
            => throw new NotSupportedException("no run-time code generation");
        public static ModuleBuilder DefineDynamicModule(AssemblyBuilder b, string n, bool symbols)
            => throw new NotSupportedException("no run-time code generation");
    }

    // What Odin's EmitUtilities generated at run time, through reflection: one object per member, its Invoke bound to
    // Odin's WeakValueGetter (object (ref object)), WeakValueSetter (void (ref object, object)) or an Action.
    public sealed class FieldGetter { readonly FieldInfo f; public FieldGetter(FieldInfo f) { this.f = f; } public object Invoke(ref object o) => f.GetValue(o); }
    public sealed class FieldSetter { readonly FieldInfo f; public FieldSetter(FieldInfo f) { this.f = f; } public void Invoke(ref object o, object v) => f.SetValue(o, v); }
    public sealed class PropertyGetter { readonly PropertyInfo p; public PropertyGetter(PropertyInfo p) { this.p = p; } public object Invoke(ref object o) => p.GetValue(o, null); }
    public sealed class PropertySetter { readonly PropertyInfo p; public PropertySetter(PropertyInfo p) { this.p = p; } public void Invoke(ref object o, object v) => p.SetValue(o, v, null); }
    public sealed class MethodCaller<T> { readonly MethodInfo m; public MethodCaller(MethodInfo m) { this.m = m; } public void Invoke(T o) => m.Invoke(o, null); }
    public sealed class MethodCaller<T, A> { readonly MethodInfo m; public MethodCaller(MethodInfo m) { this.m = m; } public void Invoke(T o, A a) => m.Invoke(o, new object[] { a }); }
}
