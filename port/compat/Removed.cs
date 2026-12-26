// Stand-ins for engine types Unity 6 removed that Blasphemous's assemblies (mostly PlayMaker's and iTween's action
// libraries) still name. They do nothing: they exist so the code that names them compiles and loads.
using UnityEngine;

namespace BlasCompat
{
    public class GUIElement : Behaviour
    {
        public bool HitTest(Vector3 p) => false;
        public bool HitTest(Vector3 p, Camera c) => false;
        public Rect GetScreenRect() => default;
    }
    public class GUIText : GUIElement
    {
        public string text { get; set; }
        public Font font { get; set; }
        public Material material { get; set; }
        public TextAlignment alignment { get; set; }
        public TextAnchor anchor { get; set; }
        public int fontSize { get; set; }
        public Color color { get; set; }
    }
    public class GUITexture : GUIElement
    {
        public Color color { get; set; }
        public Texture texture { get; set; }
        public Rect pixelInset { get; set; }
    }
    // A Texture so that casts from Material.mainTexture still verify; no object is ever one.
    public class MovieTexture : Texture
    {
        public bool loop { get; set; }
        public bool isPlaying => false;
        public AudioClip audioClip => null;
        public float duration => 0f;
        public void Play() { }
        public void Pause() { }
        public void Stop() { }
    }
    public class ProceduralMaterial : Material
    {
        public ProceduralMaterial() : base((Shader)null) { }
        public void RebuildTextures() { }
        public void RebuildTexturesImmediately() { }
        public void SetProceduralBoolean(string n, bool v) { }
        public void SetProceduralColor(string n, Color v) { }
        public void SetProceduralFloat(string n, float v) { }
        public void SetProceduralVector(string n, Vector4 v) { }
    }
    // Legacy networking, named by PlayMaker's event data.
    public class BitStream
    {
        public bool isWriting => false;
        public void Serialize(ref bool v) { }
        public void Serialize(ref char v) { }
        public void Serialize(ref int v) { }
        public void Serialize(ref float v) { }
        public void Serialize(ref Quaternion v) { }
        public void Serialize(ref Vector3 v) { }
    }
    public class RPC : System.Attribute { }
    public struct NetworkPlayer { }
    public struct NetworkMessageInfo { }
    public enum MasterServerEvent { }
    public enum NetworkDisconnection { }
    public enum NetworkConnectionError { }
    public enum AnalyticsResult { Ok, NotInitialized, AnalyticsDisabled, TooManyItems, SizeLimitReached, TooManyRequests, InvalidData, UnsupportedPlatform }
}
