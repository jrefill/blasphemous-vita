// What the game's own 2017.4 UnityEngine.UI.dll needs from Unity 6's engine: UIVertex's UVs became Vector4, and with
// them CanvasRenderer's stream helpers. Approach from mrb-radical's Ugui53.cs (MIT, port/code/LICENSE.mrb-radical).
using System;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.Playables;

namespace BlasCompat
{
    public static class Ugui2017
    {
        public static Vector2 UvRead(Vector4 v) => new Vector2(v.x, v.y);
        public static Vector4 UvWrite(Vector2 v) => new Vector4(v.x, v.y, 0f, 0f);

        static readonly List<Vector4>[] wide = { new List<Vector4>(), new List<Vector4>(), new List<Vector4>(), new List<Vector4>() };

        static List<Vector4> Widen(List<Vector2> src, int i)
        {
            var dst = wide[i];
            dst.Clear();
            if (src != null) foreach (var v in src) dst.Add(v);
            return dst;
        }
        static void Narrow(int i, List<Vector2> dst)
        {
            if (dst == null) return;
            dst.Clear();
            foreach (var v in wide[i]) dst.Add(v);
        }

        public static void AddUIVertexStream(List<UIVertex> verts, List<Vector3> pos, List<Color32> col, List<Vector2> a,
            List<Vector2> b, List<Vector2> c, List<Vector2> d, List<Vector3> nrm, List<Vector4> tan)
        {
            CanvasRenderer.AddUIVertexStream(verts, pos, col, Widen(a, 0), Widen(b, 1), Widen(c, 2), Widen(d, 3), nrm, tan);
            Narrow(0, a); Narrow(1, b); Narrow(2, c); Narrow(3, d);
        }
        public static void CreateUIVertexStream(List<UIVertex> verts, List<Vector3> pos, List<Color32> col, List<Vector2> a,
            List<Vector2> b, List<Vector2> c, List<Vector2> d, List<Vector3> nrm, List<Vector4> tan, List<int> idx)
            => CanvasRenderer.CreateUIVertexStream(verts, pos, col, Widen(a, 0), Widen(b, 1), Widen(c, 2), Widen(d, 3), nrm, tan, idx);
        public static void SplitUIVertexStreams(List<UIVertex> verts, List<Vector3> pos, List<Color32> col, List<Vector2> a,
            List<Vector2> b, List<Vector2> c, List<Vector2> d, List<Vector3> nrm, List<Vector4> tan, List<int> idx)
        {
            foreach (var w in wide) w.Clear();
            CanvasRenderer.SplitUIVertexStreams(verts, pos, col, wide[0], wide[1], wide[2], wide[3], nrm, tan, idx);
            Narrow(0, a); Narrow(1, b); Narrow(2, c); Narrow(3, d);
        }
        public static Delegate CreateDelegate(Type t, MethodInfo m) => Delegate.CreateDelegate(t, m);
    }

    // TODO(cutscenes): Timeline 2017 names a track's output kind through these; Unity 6 fixes it when the binding is
    // created. Until Timeline is ported the kind is dropped, so timeline tracks create no outputs.
    public enum StreamType { Animation, Audio, Video, None }
    public static class Timeline2017
    {
        public static void SetStreamType(ref PlayableBinding b, StreamType t) { }
        public static void SetSourceBindingType(ref PlayableBinding b, Type t) { }
        public static StreamType GetStreamType(ref PlayableBinding b) => StreamType.None;
    }
}
