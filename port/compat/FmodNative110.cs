// FMOD Studio 1.10 entry points on the port's FMOD runtime (FmodNative/FmodRuntime/FmodInstance, after
// xob0t/rubinite-radical, which implements the 2.x API): parameter instances, parameter values by name and index,
// listener attributes without attenuation, event callbacks (created, stopped, timeline markers and beats, programmer
// sounds) and the few core-API calls the game's programmer sounds make (getSoundInfo -> createSound -> getSubSound ->
// getLength -> release). Blasphemous plays its voice-over that way: the key names a subsound of a VoiceOver_* bank
// (FmodData/keys.txt, written by port/fmod/export.py).
//
// The port's rewriter (port/code, "redirect_pinvoke") points every fmodstudio P/Invoke at the static method here or in
// FmodNative.cs of the same name whose parameters are its own with FMOD's types converted: an enum by value -> its
// underlying type, a struct by reference or by value -> its address, a delegate -> System.Delegate followed by an
// invoker taking the delegate and the delegate's converted parameters.
//
// Copyright (c) 2026 the Blasphemous Vita port; the runtime it extends is (c) 2026 xob0t (MIT License).

using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using UnityEngine;

namespace RubFmod
{
    // What plays an instance instead of its timeline (a programmer sound).
    abstract class FmodExternal
    {
        internal abstract bool Tick(FmodInstance instance); // false: finished
        internal abstract void Stop();
    }

    public static unsafe partial class FmodNative
    {
        const int KindParameter = 8, KindSound = 9;
        const int ERR_NOTREADY = 46; // FMOD_ERR_NOTREADY: the stand-in for "no such key"

        // FMOD.Studio.EVENT_CALLBACK_TYPE (1.10)
        const uint CB_CREATED = 0x1, CB_DESTROYED = 0x2, CB_STARTED = 0x8, CB_STOPPED = 0x20,
            CB_CREATE_PROGRAMMER_SOUND = 0x80, CB_DESTROY_PROGRAMMER_SOUND = 0x100, CB_TIMELINE_MARKER = 0x800, CB_TIMELINE_BEAT = 0x1000;

        // ------------------------------------------------------------ parameter instances

        // A parameter instance is an (event instance, parameter slot) pair, kept in a table its handle indexes. A row
        // is reused only once its instance is gone.
        struct ParameterRow { public IntPtr Instance; public int Slot; }
        static readonly List<ParameterRow> parameterRows = new List<ParameterRow>();
        static readonly Dictionary<long, int> parameterRowOf = new Dictionary<long, int>();
        static int parameterCursor;

        static IntPtr ParameterHandle(IntPtr instance, int slot)
        {
            long key = ((long)instance.ToInt32() << 16) ^ (uint)slot;
            int row;
            if (parameterRowOf.TryGetValue(key, out row)) return Handle(KindParameter, 0, row);
            if (parameterRows.Count < 0xFFFF) { row = parameterRows.Count; parameterRows.Add(new ParameterRow()); }
            else
            {
                row = -1;
                for (int n = 0; n < parameterRows.Count; n++)
                {
                    int i = (parameterCursor + n) % parameterRows.Count;
                    if (InstanceOf(parameterRows[i].Instance) != null) continue;
                    row = i;
                    break;
                }
                if (row < 0) return IntPtr.Zero;
                parameterCursor = row + 1;
                ParameterRow old = parameterRows[row];
                parameterRowOf.Remove(((long)old.Instance.ToInt32() << 16) ^ (uint)old.Slot);
            }
            parameterRows[row] = new ParameterRow { Instance = instance, Slot = slot };
            parameterRowOf[key] = row;
            return Handle(KindParameter, 0, row);
        }

        static FmodInstance ParameterOf(IntPtr handle, out int slot)
        {
            slot = -1;
            if (!initialized || KindOf(handle) != KindParameter) return null;
            int row = IndexOf(handle);
            if (row >= parameterRows.Count) return null;
            FmodInstance instance = InstanceOf(parameterRows[row].Instance);
            if (instance == null) return null;
            slot = parameterRows[row].Slot;
            return slot < instance.Event.Data.parameters.Length ? instance : null;
        }

        // FMOD.Studio.PARAMETER_DESCRIPTION (1.10): name, index, minimum, maximum, defaultvalue, type.
        static int WriteParameter110(FmodEvent ev, int slot, IntPtr address)
        {
            if (address == IntPtr.Zero) return ERR_INVALID_PARAM;
            if (slot < 0 || slot >= ev.Data.parameters.Length) return ERR_EVENT_NOTFOUND;
            int index = ev.Data.parameters[slot];
            FmodParameterData data = FmodRuntime.Data.parameters[index];
            if (parameterNames[index] == IntPtr.Zero)
            {
                byte[] bytes = Encoding.UTF8.GetBytes(data.name + "\0");
                parameterNames[index] = Marshal.AllocHGlobal(bytes.Length);
                Marshal.Copy(bytes, 0, parameterNames[index], bytes.Length);
            }
            byte* p = (byte*)address;
            *(IntPtr*)p = parameterNames[index];
            p += IntPtr.Size;
            *(int*)p = slot;
            *(float*)(p + 4) = data.minimum;
            *(float*)(p + 8) = data.maximum;
            *(float*)(p + 12) = data.defaultValue;
            *(int*)(p + 16) = data.distance ? 1 : 0;
            return OK;
        }

        public static int FMOD_Studio_EventInstance_GetParameter(IntPtr _event, byte[] name, out IntPtr parameter)
        {
            parameter = IntPtr.Zero;
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            int slot = EventParameter(instance.Event, Text(name));
            if (slot < 0) return ERR_EVENT_NOTFOUND;
            parameter = ParameterHandle(_event, slot);
            return OK;
        }

        public static int FMOD_Studio_EventInstance_GetParameterByIndex(IntPtr _event, int index, out IntPtr parameter)
        {
            parameter = IntPtr.Zero;
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            if (index < 0 || index >= instance.Event.Data.parameters.Length) return ERR_INVALID_PARAM;
            parameter = ParameterHandle(_event, index);
            return OK;
        }

        public static int FMOD_Studio_EventInstance_GetParameterCount(IntPtr _event, out int count)
        {
            FmodInstance instance = InstanceOf(_event);
            count = instance != null ? instance.Event.Data.parameters.Length : 0;
            return instance != null ? OK : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventInstance_GetParameterValue(IntPtr _event, byte[] name, out float value, out float finalvalue)
        {
            return FMOD_Studio_EventInstance_GetParameterByName(_event, name, out value, out finalvalue);
        }

        public static int FMOD_Studio_EventInstance_SetParameterValue(IntPtr _event, byte[] name, float value)
        {
            return FMOD_Studio_EventInstance_SetParameterByName(_event, name, value, false);
        }

        public static int FMOD_Studio_EventInstance_GetParameterValueByIndex(IntPtr _event, int index, out float value, out float finalvalue)
        {
            value = finalvalue = 0f;
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            if (index < 0 || index >= instance.Event.Data.parameters.Length) return ERR_INVALID_PARAM;
            value = finalvalue = instance.Parameter(index);
            return OK;
        }

        public static int FMOD_Studio_EventInstance_SetParameterValueByIndex(IntPtr _event, int index, float value)
        {
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            if (index < 0 || index >= instance.Event.Data.parameters.Length) return ERR_INVALID_PARAM;
            instance.SetParameter(index, value);
            return OK;
        }

        public static int FMOD_Studio_EventInstance_SetParameterValuesByIndices(IntPtr _event, int[] indices, float[] values, int count)
        {
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            for (int i = 0; i < count; i++)
                if (indices[i] >= 0 && indices[i] < instance.Event.Data.parameters.Length) instance.SetParameter(indices[i], values[i]);
            return OK;
        }

        public static bool FMOD_Studio_ParameterInstance_IsValid(IntPtr parameter)
        {
            int slot;
            return ParameterOf(parameter, out slot) != null;
        }

        public static int FMOD_Studio_ParameterInstance_GetValue(IntPtr parameter, out float value)
        {
            int slot;
            FmodInstance instance = ParameterOf(parameter, out slot);
            value = instance != null ? instance.Parameter(slot) : 0f;
            return instance != null ? OK : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_ParameterInstance_SetValue(IntPtr parameter, float value)
        {
            int slot;
            FmodInstance instance = ParameterOf(parameter, out slot);
            if (instance == null) return ERR_INVALID_HANDLE;
            instance.SetParameter(slot, value);
            return OK;
        }

        public static int FMOD_Studio_ParameterInstance_GetDescription(IntPtr parameter, IntPtr description)
        {
            int slot;
            FmodInstance instance = ParameterOf(parameter, out slot);
            return instance != null ? WriteParameter110(instance.Event, slot, description) : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventDescription_GetParameterCount(IntPtr eventdescription, out int count)
        {
            FmodEvent ev = EventOf(eventdescription);
            count = ev != null ? ev.Data.parameters.Length : 0;
            return ev != null ? OK : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventDescription_GetParameterByIndex(IntPtr eventdescription, int index, IntPtr parameter)
        {
            FmodEvent ev = EventOf(eventdescription);
            return ev != null ? WriteParameter110(ev, index, parameter) : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventDescription_GetParameter(IntPtr eventdescription, byte[] name, IntPtr parameter)
        {
            FmodEvent ev = EventOf(eventdescription);
            return ev != null ? WriteParameter110(ev, EventParameter(ev, Text(name)), parameter) : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventDescription_GetMinimumDistance(IntPtr eventdescription, out float distance)
        {
            float max;
            return FMOD_Studio_EventDescription_GetMinMaxDistance(eventdescription, out distance, out max);
        }

        public static int FMOD_Studio_EventDescription_GetMaximumDistance(IntPtr eventdescription, out float distance)
        {
            float min;
            return FMOD_Studio_EventDescription_GetMinMaxDistance(eventdescription, out min, out distance);
        }

        public static int FMOD_Studio_EventDescription_HasCue(IntPtr eventdescription, out bool cue)
        {
            FmodEvent ev = EventOf(eventdescription);
            cue = false;
            return ev != null ? OK : ERR_INVALID_HANDLE;
        }

        public static int FMOD_Studio_EventInstance_TriggerCue(IntPtr _event) { return FMOD_Studio_EventInstance_KeyOff(_event); }

        // ------------------------------------------------------------ system

        public static int FMOD_Studio_System_GetLowLevelSystem(IntPtr system, out IntPtr lowlevel) { return FMOD_Studio_System_GetCoreSystem(system, out lowlevel); }

        public static int FMOD_Studio_System_SetListenerAttributes(IntPtr system, int listener, IntPtr attributes)
        {
            return FMOD_Studio_System_SetListenerAttributes(system, listener, attributes, IntPtr.Zero);
        }

        public static int FMOD_Studio_System_GetListenerAttributes(IntPtr system, int listener, IntPtr attributes)
        {
            return FMOD_Studio_System_GetListenerAttributes(system, listener, attributes, IntPtr.Zero);
        }

        public static int FMOD_Studio_System_GetBankByID(IntPtr system, IntPtr id, out IntPtr bank) { return ById(id, KindBank, out bank); }

        // The master channel group's volume is the master bus's fader.
        public static int FMOD5_System_GetMasterChannelGroup(IntPtr system, out IntPtr channelgroup)
        {
            Initialize();
            channelgroup = FmodRuntime.Buses.Length > 0 ? Handle(KindBus, 0, MasterBusIndex()) : IntPtr.Zero;
            return channelgroup != IntPtr.Zero ? OK : ERR_INVALID_HANDLE;
        }

        static int MasterBusIndex()
        {
            for (int i = 0; i < FmodRuntime.Buses.Length; i++) if (FmodRuntime.Buses[i].Parent == null) return i;
            return 0;
        }

        public static int FMOD5_ChannelGroup_SetVolume(IntPtr channelgroup, float volume) { return FMOD_Studio_Bus_SetVolume(channelgroup, volume); }

        public static int FMOD5_ChannelGroup_GetVolume(IntPtr channelgroup, out float volume)
        {
            FmodBus b = BusOf(channelgroup);
            volume = b != null ? b.Fader : 0f;
            return b != null ? OK : ERR_INVALID_HANDLE;
        }

        // ------------------------------------------------------------ programmer sounds

        sealed class Key { public string Bank; public int Subsound, Samples, Rate; }
        static List<Key> keys;
        // A key's rows, one per language bank holding it: the first loaded bank's plays.
        static Dictionary<string, List<int>> keyRows;

        static void LoadKeys()
        {
            if (keys != null) return;
            keys = new List<Key>();
            keyRows = new Dictionary<string, List<int>>(StringComparer.Ordinal);
            string path = System.IO.Path.Combine(Application.streamingAssetsPath, "FmodData/keys.txt");
            if (!System.IO.File.Exists(path)) { Report("no programmer-sound keys (" + path + ")"); return; }
            foreach (string line in System.IO.File.ReadAllLines(path))
            {
                string[] f = line.Split('\t');
                if (f.Length < 5) continue;
                keys.Add(new Key { Bank = f[0], Subsound = int.Parse(f[1]), Samples = int.Parse(f[3]), Rate = int.Parse(f[4]) });
                List<int> rows;
                if (!keyRows.TryGetValue(f[2], out rows)) keyRows[f[2]] = rows = new List<int>();
                rows.Add(keys.Count - 1);
            }
        }

        static int FindKey(string name)
        {
            LoadKeys();
            List<int> found;
            if (!keyRows.TryGetValue(name, out found)) return -1;
            foreach (int i in found)
            {
                int bank = BankIndex(keys[i].Bank);
                if (bank >= 0 && bankLoaded[bank]) return i;
            }
            return found[0];
        }

        // FMOD.Studio.SOUND_INFO (1.10): name_or_data, mode, exinfo, subsoundindex. Only name_or_data and mode are
        // written: name_or_data is the key's sound handle, which carries its subsound.
        public static int FMOD_Studio_System_GetSoundInfo(IntPtr system, byte[] key, IntPtr info)
        {
            Initialize();
            int index = FindKey(Text(key));
            if (index < 0)
            {
                Report("no programmer-sound key " + Text(key));
                return ERR_EVENT_NOTFOUND;
            }
            *(IntPtr*)info = Handle(KindSound, 0, index);
            *(uint*)((byte*)info + IntPtr.Size) = 0;
            return OK;
        }

        static Key KeyOf(IntPtr sound)
        {
            if (KindOf(sound) != KindSound || keys == null) return null;
            int index = IndexOf(sound);
            return index < keys.Count ? keys[index] : null;
        }

        public static int FMOD5_System_CreateSound(IntPtr system, IntPtr name_or_data, uint mode, IntPtr exinfo, out IntPtr sound)
        {
            sound = KeyOf(name_or_data) != null ? name_or_data : IntPtr.Zero;
            return sound != IntPtr.Zero ? OK : ERR_FILE_NOTFOUND;
        }

        public static int FMOD5_System_CreateSound(IntPtr system, byte[] name_or_data, uint mode, IntPtr exinfo, out IntPtr sound)
        {
            sound = IntPtr.Zero;
            Report("createSound from a file or memory: not supported");
            return ERR_FILE_NOTFOUND;
        }

        public static int FMOD5_Sound_GetSubSound(IntPtr sound, int index, out IntPtr subsound)
        {
            subsound = KeyOf(sound) != null ? sound : IntPtr.Zero;
            return subsound != IntPtr.Zero ? OK : ERR_INVALID_HANDLE;
        }

        // FMOD.TIMEUNIT: MS 1, PCM 2, PCMBYTES 4.
        public static int FMOD5_Sound_GetLength(IntPtr sound, out uint length, uint unit)
        {
            Key key = KeyOf(sound);
            length = 0;
            if (key == null) return ERR_INVALID_HANDLE;
            if (unit == 2) length = (uint)key.Samples;
            else if (unit == 4) length = (uint)key.Samples * 2;
            else length = (uint)((long)key.Samples * 1000 / Math.Max(1, key.Rate));
            return OK;
        }

        public static int FMOD5_Sound_Release(IntPtr sound) { return KeyOf(sound) != null ? OK : ERR_INVALID_HANDLE; }

        // A programmer sound plays on its own AudioSource, routed to its event's bus, and holds its instance until done.
        sealed class ProgrammerVoice : FmodExternal
        {
            internal AudioSource Source;
            internal double End;
            bool begun, paused;

            internal override bool Tick(FmodInstance instance)
            {
                if (Source == null) return false;
                if (!begun) { begun = true; End = AudioSettings.dspTime + (Source.clip != null ? Source.clip.length : 0f) + 0.05; Source.Play(); }
                Source.volume = Mathf.Clamp01(instance.Volume * (instance.Event.Gain > 0f ? instance.Event.Gain : 1f));
                bool pause = instance.Paused || (instance.Event.Bus != null && instance.Event.Bus.ChainPaused);
                if (pause != paused) { paused = pause; if (pause) Source.Pause(); else Source.UnPause(); }
                if (paused) End += Time.unscaledDeltaTime;
                if (AudioSettings.dspTime < End) return true;
                Stop();
                return false;
            }

            internal override void Stop()
            {
                if (Source == null) return;
                Source.Stop();
                Source.clip = null;
                spareSources.Push(Source);
                Source = null;
            }
        }

        static readonly Stack<AudioSource> spareSources = new Stack<AudioSource>();
        static GameObject voiceHost;

        static ProgrammerVoice PlayKey(FmodInstance instance, Key key)
        {
            AudioClip clip;
            try { clip = Radical.Audio.CreateFsb5Clip(System.IO.Path.Combine(Application.streamingAssetsPath, key.Bank), key.Subsound, true); }
            catch (Exception e) { Report("programmer sound " + key.Bank + "#" + key.Subsound + ": " + e.Message); return null; }
            if (clip == null) return null;
            if (voiceHost == null)
            {
                voiceHost = new GameObject("FmodProgrammerSounds");
                UnityEngine.Object.DontDestroyOnLoad(voiceHost);
            }
            AudioSource source = spareSources.Count > 0 ? spareSources.Pop() : voiceHost.AddComponent<AudioSource>();
            source.playOnAwake = false;
            source.loop = false;
            source.spatialBlend = 0f;
            source.clip = clip;
            FmodBus bus = instance.Event.Bus;
            FmodBus mixer = bus != null ? (bus.EffectiveMixerBus ?? bus) : null;
            Radical.Audio.SetSourceBus(source, mixer != null ? mixer.MixerBusId : 0, 1f);
            return new ProgrammerVoice { Source = source };
        }

        // ------------------------------------------------------------ callbacks

        sealed class Callback
        {
            public FmodInstance Instance;
            public IntPtr Handle;
            public Delegate Target;
            public Func<Delegate, uint, IntPtr, IntPtr, int> Invoke;
            public uint Mask;
            public bool Created, StopSent, ProgrammerSent;
            public int LastState = FmodInstance.STOPPED;
            public double LastCursor = -1;
            public long LastBeat = long.MinValue;
            public IntPtr Sound;
        }

        static readonly Dictionary<FmodInstance, Callback> callbacks = new Dictionary<FmodInstance, Callback>();
        static readonly List<Callback> callbackList = new List<Callback>();
        static bool callbackHooked;
        static IntPtr scratch, emptyName;
        static readonly Dictionary<string, IntPtr> markerNames = new Dictionary<string, IntPtr>(StringComparer.Ordinal);

        public static int FMOD_Studio_EventInstance_SetCallback(IntPtr _event, Delegate callback, Func<Delegate, uint, IntPtr, IntPtr, int> invoke, uint callbackmask)
        {
            FmodInstance instance = InstanceOf(_event);
            if (instance == null) return ERR_INVALID_HANDLE;
            Callback c;
            if (callback == null)
            {
                if (callbacks.TryGetValue(instance, out c)) { callbacks.Remove(instance); callbackList.Remove(c); }
                return OK;
            }
            if (!callbacks.TryGetValue(instance, out c))
            {
                c = new Callback { Instance = instance, Handle = _event };
                callbacks[instance] = c;
                callbackList.Add(c);
            }
            c.Target = callback;
            c.Invoke = invoke;
            c.Mask = callbackmask;
            if (!callbackHooked)
            {
                callbackHooked = true;
                FmodRuntime.OnTick += TickCallbacks;
                scratch = Marshal.AllocHGlobal(64);
                emptyName = Marshal.AllocHGlobal(1);
                *(byte*)emptyName = 0;
            }
            return OK;
        }

        public static int FMOD_Studio_EventDescription_SetCallback(IntPtr eventdescription, Delegate callback, Func<Delegate, uint, IntPtr, IntPtr, int> invoke, uint callbackmask)
        {
            Report("EventDescription.setCallback: not supported");
            return EventOf(eventdescription) != null ? OK : ERR_INVALID_HANDLE;
        }

        static void Fire(Callback c, uint type, IntPtr parameters)
        {
            if ((c.Mask & type) == 0 || c.Invoke == null) return;
            IntPtr handle = c.Handle;
            try { c.Invoke(c.Target, type, new IntPtr(&handle), parameters); }
            catch (Exception e) { Debug.LogException(e); }
        }

        static IntPtr MarkerName(string name)
        {
            IntPtr p;
            if (markerNames.TryGetValue(name ?? "", out p)) return p;
            byte[] bytes = Encoding.UTF8.GetBytes((name ?? "") + "\0");
            p = Marshal.AllocHGlobal(bytes.Length);
            Marshal.Copy(bytes, 0, p, bytes.Length);
            return markerNames[name ?? ""] = p;
        }

        static void TickCallbacks()
        {
            for (int i = callbackList.Count - 1; i >= 0; i--)
            {
                if (i >= callbackList.Count) continue;
                Callback c = callbackList[i];
                FmodInstance instance = c.Instance;
                if (InstanceOf(c.Handle) != instance) { Forget(c); continue; }
                if (!c.Created) { c.Created = true; Fire(c, CB_CREATED, IntPtr.Zero); }
                int state = instance.State;
                if (state != FmodInstance.STOPPED && c.LastState == FmodInstance.STOPPED)
                {
                    c.StopSent = c.ProgrammerSent = false;
                    c.LastCursor = -1;
                    c.LastBeat = long.MinValue;
                    Fire(c, CB_STARTED, IntPtr.Zero);
                    if ((c.Mask & CB_CREATE_PROGRAMMER_SOUND) != 0) StartProgrammerSound(c);
                }
                if (state == FmodInstance.PLAYING && !instance.PendingStart) Timeline(c);
                if (state == FmodInstance.STOPPED && c.LastState != FmodInstance.STOPPED) Stopped(c);
                c.LastState = state;
            }
        }

        static void StartProgrammerSound(Callback c)
        {
            c.ProgrammerSent = true;
            // FMOD.Studio.PROGRAMMER_SOUND_PROPERTIES (1.10): name, sound, subsoundIndex.
            byte* p = (byte*)scratch;
            *(IntPtr*)p = emptyName;
            *(IntPtr*)(p + IntPtr.Size) = IntPtr.Zero;
            *(int*)(p + 2 * IntPtr.Size) = -1;
            Fire(c, CB_CREATE_PROGRAMMER_SOUND, scratch);
            c.Sound = *(IntPtr*)(p + IntPtr.Size);
            Key key = KeyOf(c.Sound);
            if (key == null) return;
            ProgrammerVoice voice = PlayKey(c.Instance, key);
            if (voice != null) c.Instance.External = voice;
        }

        static void Timeline(Callback c)
        {
            if ((c.Mask & (CB_TIMELINE_MARKER | CB_TIMELINE_BEAT)) == 0) return;
            FmodEventData data = c.Instance.Event.Data;
            double cursor = c.Instance.TimelineSamples;
            double from = c.LastCursor;
            if (cursor < from) from = Math.Max(-1, cursor - Math.Max(Time.unscaledDeltaTime, 0.001f) * 48000.0);
            c.LastCursor = cursor;
            if ((c.Mask & CB_TIMELINE_MARKER) != 0 && data.markers != null)
            {
                for (int m = 0; m < data.markers.Length; m++)
                {
                    FmodMarkerData marker = data.markers[m];
                    if (marker.position <= from || marker.position > cursor) continue;
                    // FMOD.Studio.TIMELINE_MARKER_PROPERTIES (1.10): name, position (ms).
                    byte* p = (byte*)scratch;
                    *(IntPtr*)p = MarkerName(marker.name);
                    *(int*)(p + IntPtr.Size) = (int)(marker.position / 48);
                    Fire(c, CB_TIMELINE_MARKER, scratch);
                }
            }
            if ((c.Mask & CB_TIMELINE_BEAT) != 0 && data.tempos != null && data.tempos.Length > 0)
            {
                FmodTempoData tempo = null;
                for (int t = 0; t < data.tempos.Length; t++)
                    if (data.tempos[t].position <= cursor && (tempo == null || data.tempos[t].position >= tempo.position)) tempo = data.tempos[t];
                if (tempo == null) return;
                double beatLength = 60.0 / Math.Max(1f, tempo.bpm) * 48000.0 * 4.0 / Math.Max(1, tempo.lower);
                long beat = (long)Math.Floor((cursor - tempo.position) / beatLength);
                long id = ((long)tempo.position << 20) + beat;
                if (id == c.LastBeat) return;
                c.LastBeat = id;
                int upper = Math.Max(1, tempo.upper);
                // FMOD.Studio.TIMELINE_BEAT_PROPERTIES (1.10): bar, beat, position, tempo, upper, lower.
                int* q = (int*)scratch;
                q[0] = (int)(beat / upper) + 1;
                q[1] = (int)(beat % upper) + 1;
                q[2] = (int)((tempo.position + beat * beatLength) / 48);
                *(float*)(q + 3) = tempo.bpm;
                q[4] = upper;
                q[5] = Math.Max(1, tempo.lower);
                Fire(c, CB_TIMELINE_BEAT, scratch);
            }
        }

        static void Stopped(Callback c)
        {
            if (c.StopSent) return;
            c.StopSent = true;
            if (c.Instance.External != null) { c.Instance.External.Stop(); c.Instance.External = null; }
            Fire(c, CB_STOPPED, IntPtr.Zero);
            if (c.Sound != IntPtr.Zero)
            {
                byte* p = (byte*)scratch;
                *(IntPtr*)p = emptyName;
                *(IntPtr*)(p + IntPtr.Size) = c.Sound;
                *(int*)(p + 2 * IntPtr.Size) = -1;
                c.Sound = IntPtr.Zero;
                Fire(c, CB_DESTROY_PROGRAMMER_SOUND, scratch);
            }
        }

        static void Forget(Callback c)
        {
            callbacks.Remove(c.Instance);
            callbackList.Remove(c);
        }

        // Before an instance's slot goes: its last callbacks, while its handle (and user data) are still valid.
        static void BeforeRecycle(FmodInstance instance)
        {
            if (instance.External != null) { instance.External.Stop(); instance.External = null; }
            Callback c;
            if (!callbacks.TryGetValue(instance, out c)) return;
            if (c.LastState != FmodInstance.STOPPED || c.Sound != IntPtr.Zero) Stopped(c);
            Fire(c, CB_DESTROYED, IntPtr.Zero);
            Forget(c);
        }
    }
}
