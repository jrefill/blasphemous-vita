using UnityEngine;

namespace BlasCompat
{
    // The options menu's V-Sync row, as a frame-rate cap (Rewriter.FpsCap): on = every refresh of the screen (60), off =
    // every second one (30). Slow rooms change between 30 and 60 from frame to frame; at 30 nearly every frame is in time.
    public static class FpsCap
    {
        public static bool Thirty => QualitySettings.vSyncCount == 2;

        // The smoothed frame rate at which a loaded room is shown, asked once a frame (Rewriter.ShorterLoadWait). Capped at
        // 30 it never gets to 40, and no lower number works: the game limits deltaTime to 1/30 s, so the smoothed rate reads
        // 30 however slow the frames are. There, five frames in a row must be on time instead, by the real clock: Radical
        // shortens unscaledDeltaTime too, after a frame that loaded a scene, and a big room loads one in nearly every frame.
        // The game itself gives up after about 90 frames.
        public static float LoadWait()
        {
            if (!Thirty) return 40f;
            float now = Time.realtimeSinceStartup;
            onTime = now - lastAsked < 0.042f ? onTime + 1 : 0;
            lastAsked = now;
            return onTime >= 5 ? 0f : float.PositiveInfinity;
        }
        static float lastAsked;
        static int onTime;

        public static string Label(string language)
        {
            switch (Two(language))
            {
                case "en": return "FPS cap";
                case "es": return "Límite de FPS";
                case "fr": return "Limite de FPS";
                case "de": return "FPS-Limit";
                case "it": return "Limite FPS";
                case "pt": return "Limite de FPS";
                default: return "FPS";
            }
        }

        public static string Value(bool sixty) => sixty ? "60 FPS" : "30 FPS";

        // What the choice means, on a line of its own; nothing in the languages it isn't written in.
        public static string Note(bool sixty, string language)
        {
            switch (Two(language))
            {
                case "en": return sixty ? "More fluid, less stable" : "More stable, less fluid";
                case "es": return sixty ? "Más fluido, menos estable" : "Más estable, menos fluido";
                case "fr": return sixty ? "Plus fluide, moins stable" : "Plus stable, moins fluide";
                case "de": return sixty ? "Flüssiger, weniger stabil" : "Stabiler, weniger flüssig";
                case "it": return sixty ? "Più fluido, meno stabile" : "Più stabile, meno fluido";
                case "pt": return sixty ? "Mais fluido, menos estável" : "Mais estável, menos fluido";
                default: return "";
            }
        }

        static string Two(string language) => language != null && language.Length >= 2 ? language.Substring(0, 2).ToLowerInvariant() : "";

        // The note's text object: a copy of the row's value, below the list. Made the first time the menu is shown.
        static GameObject note;
        public static GameObject NoteObject(GameObject row)
        {
            if (note != null) return note;
            var menu = row.transform.parent.parent;
            note = Object.Instantiate(row.transform.Find("Text").gameObject, menu, false);
            note.name = "FpsCapNote";
            var r = (RectTransform)note.transform;
            r.anchorMin = r.anchorMax = r.pivot = new Vector2(0.5f, 0.5f);
            r.sizeDelta = new Vector2(400f, 20f);
            r.anchoredPosition = new Vector2(0f, -80f);
            return note;
        }
    }
}
