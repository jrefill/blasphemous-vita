using System;
using System.Reflection;
using UnityEngine;

namespace BlasCompat
{
    // Reports what run-time reflection can see. Only a test run calls it (RADICAL_TEST_CALLS).
    public static class Probe
    {
        public static void Run()
        {
            const string name = "Gameplay.GameControllers.Enemies.Framework.IA.EnemyBehaviour";
            var all = AppDomain.CurrentDomain.GetAssemblies();
            Debug.Log("[probe] assemblies " + all.Length + ": " + string.Join(" ", Array.ConvertAll(all, a => a.GetName().Name)));
            Debug.Log("[probe] Type.GetType " + Type.GetType(name));
            Type found = null;
            foreach (var a in all) { var t = a.GetType(name); if (t != null) { found = t; Debug.Log("[probe] in " + a.FullName); } }
            found = found ?? Type.GetType(name + ", Assembly-CSharp");
            Debug.Log("[probe] found " + found);
            if (found != null)
            {
                Debug.Log("[probe] methods " + found.GetMethods((BindingFlags)124).Length + " Idle " + found.GetMethod("Idle", new Type[0])
                    + " Idle124 " + found.GetMethod("Idle", (BindingFlags)124) + " Attack " + found.GetMethod("Attack"));
            }
            foreach (var a in all)
            {
                var s = a.GetType("ParadoxNotion.Serialization.SerializedMethodInfo");
                if (s == null) continue;
                var o = Activator.CreateInstance(s, true);
                s.GetField("_baseInfo", (BindingFlags)36).SetValue(o, name + "|Idle");
                Debug.Log("[probe] receiver " + (o is ISerializationCallbackReceiver));
                (o as ISerializationCallbackReceiver)?.OnAfterDeserialize();
                Debug.Log("[probe] method " + s.GetField("_method", (BindingFlags)36)?.GetValue(o));
            }
        }
    }
}
