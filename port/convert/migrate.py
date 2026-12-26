"""Per-class rules, Unity 2017.4.40f1 -> 6000.3.23f1, for what a match by field name can't do.

RULES[class id](ctx, value) edits the value read with the 2017.4 layout; values.fit then shapes it to 6000.3.
Structure and several rules follow mrb-radical's 5.3 converter (MIT, LICENSE.mrb-radical).
"""
import json, os, struct
from pathlib import Path

import shader
import values

SOURCE, TARGET = '2017.4.40f1', '6000.3.23f1'
# No 6000.3 layout: NetworkView, NetworkManager, MasterServerInterface, CrashReportManager, CloudWebServicesManager.
DROP_NAMES = {'NetworkView', 'NetworkManager', 'MasterServerInterface', 'CrashReportManager', 'CloudWebServicesManager'}
ALL_LAYERS = 0xFFFFFFFF
THIRD = 1 / 3


def keyframe(src, n):
    if isinstance(src, dict) and 'inWeight' not in src and 'value' in src:
        v = src['value']
        w = {k: THIRD for k in v} if isinstance(v, dict) else THIRD
        return dict(src, weightedMode=0, inWeight=w, outWeight=dict(w) if isinstance(w, dict) else w)
    return src


values.TYPE_RULES['Keyframe'] = keyframe

# 2017.4 vertex channel slots -> 6000.3's, and 2017.4 channel formats -> (6000.3 format, fixed dimension or None).
CHANNEL_SLOT = {0: 0, 1: 1, 2: 3, 3: 4, 4: 5, 5: 6, 6: 7, 7: 2}
CHANNEL_FORMAT = {0: (0, None), 1: (1, None), 2: (2, 4), 3: (6, None), 4: (10, None)}


def vertex_data(vd):
    old = vd['m_Channels']
    if len(old) != 8:
        raise ValueError(f'{len(old)} vertex channels, expected 8')
    new = [{'stream': 0, 'offset': 0, 'format': 0, 'dimension': 0} for _ in range(14)]
    for i, c in enumerate(old):
        if c['dimension']:
            f, dim = CHANNEL_FORMAT[c['format']]
            new[CHANNEL_SLOT[i]] = dict(c, format=f, dimension=dim or c['dimension'])
    vd['m_Channels'] = new


def sprite(ctx, v):
    vertex_data(v['m_RD']['m_VertexData'])


def mesh(ctx, v):
    if v.get('m_Skin'):
        ctx.note('Mesh: skin weights need moving into vertex data (TODO)')
    vertex_data(v['m_VertexData'])
    v['m_MeshMetrics[0]'] = v['m_MeshMetrics[1]'] = 1.0


def collider2d(ctx, v):
    v['m_CompositeOperation'] = 1 if v.pop('m_UsedByComposite') else 0
    for k in ('m_ForceSendLayers', 'm_ForceReceiveLayers', 'm_ContactCaptureLayers', 'm_CallbackLayers'):
        v[k] = {'m_Bits': ALL_LAYERS}


def damping(ctx, v):
    v['m_LinearDamping'] = v.pop('m_LinearDrag') if 'm_LinearDrag' in v else v.pop('m_Drag')
    v['m_AngularDamping'] = v.pop('m_AngularDrag')
    if 'm_BodyType' not in v:  # 3D: the engine computes both unless told otherwise
        v['m_ImplicitCom'] = v['m_ImplicitTensor'] = True


def joint2d(ctx, v):
    v['m_BreakAction'] = 3  # Destroy, what 2017.4 did


def hinge2d(ctx, v):
    joint2d(ctx, v)
    v['m_UseConnectedAnchor'] = True


def renderer(ctx, v):
    v['m_RenderingLayerMask'] = 1


def material(ctx, v):
    v['m_ValidKeywords'] = v.pop('m_ShaderKeywords').split()
    v['m_InvalidKeywords'] = []


def animation_clip(ctx, v):
    """6000.3 counts a streamed clip's discrete (object reference) curves apart from the continuous ones."""
    binds = v['m_ClipBindingConstant']['genericBindings']
    discrete = sum(1 for b in binds if b['isPPtrCurve'])
    s = v['m_MuscleClip']['m_Clip']['data']['m_StreamedClip']
    if discrete > s['curveCount']:
        ctx.note('AnimationClip: more object curves than streamed curves')
        discrete = s['curveCount']
    s['discreteCurveCount'] = discrete
    s['curveCount'] -= discrete
    v['m_HasGenericRootTransform'] = any(b['path'] == 0 and b['typeID'] == 4 and not b['isPPtrCurve'] for b in binds)


def animator_controller(ctx, v):
    c = v['m_Controller']
    for x in c['m_LayerArray']:
        x['data']['m_StateMachineSynchronizedLayerIndex'] = x['data'].pop('m_StateMachineMotionSetIndex')
    for x in c['m_StateMachineArray']:
        x['data']['m_SynchronizedLayerCount'] = x['data'].pop('m_MotionSetCount')


def particle_system(ctx, v):
    on = lambda m: bool(v.get(m, {}).get('enabled'))  # noqa: E731
    local = v['moveWithTransform'] == 0
    procedural = local and not (on('SubModule') or on('CollisionModule') or on('ClampVelocityModule') or on('TriggerModule')
                                or on('ExternalForcesModule') or on('TrailModule') or on('NoiseModule'))
    v['cullingMode'] = 1 if procedural else 3
    v['emitterVelocityMode'] = 1 if v.pop('useRigidbodyForVelocity') else 0
    v['UVModule']['rowMode'] = 1 if v['UVModule'].pop('randomRow') else 0
    v['ExternalForcesModule']['multiplierCurve'] = {
        'minMaxState': 0, 'scalar': (m := float(v['ExternalForcesModule'].pop('multiplier'))), 'minScalar': m,
        'maxCurve': None, 'minCurve': None}
    c = v['CollisionModule']
    c['m_Planes'] = [p for p in (c.pop(f'plane{i}') for i in range(6)) if p['m_PathID']]
    t = v['TriggerModule']
    t['primitives'] = [p for p in (t.pop(f'collisionShape{i}') for i in range(6)) if p['m_PathID']]


def time_manager(ctx, v):
    rate = 141120000
    v['Fixed Timestep'] = {'m_Count': round(v['Fixed Timestep'] * rate),
                           'm_Rate': {'m_Denominator': 1, 'm_Numerator': rate}}


def build_settings(ctx, v):
    v['m_Version'], v['m_GraphicsAPIs'] = TARGET, [2]


def quality(ctx, v):
    for q in v['m_QualitySettings']:
        q['skinWeights'], q['globalTextureMipmapLimit'] = q.pop('blendWeights'), q.pop('textureQuality')


def physics2d(ctx, v):
    v['m_BounceThreshold'] = v.pop('m_VelocityThreshold')
    v['m_SimulationMode'] = 0 if v.pop('m_AutoSimulation') else 2


def physics3d(ctx, v):
    v['m_SimulationMode'] = 0 if v.pop('m_AutoSimulation') else 2


def audio_manager(ctx, v):
    # The game played everything through FMOD, with Unity's audio off; the port plays FMOD's events on Unity's audio.
    v['m_DisableAudio'] = False


# The videos made for the Vita's decoder (port/video.py): VIDEO_CLIPS names its clips.json, else work/video's.
CLIPS = Path(os.environ.get('VIDEO_CLIPS') or Path(__file__).resolve().parents[2]/'work/video/clips.json')
_clips = None


def video_clip(ctx, v):
    global _clips
    if _clips is None: _clips = json.loads(CLIPS.read_text()) if CLIPS.is_file() else {}
    c = _clips.get(v['m_Name'])
    if not c:
        ctx.note(f"VideoClip {v['m_Name']}: no converted video (run port/video.py): the original stays")
        return
    v['m_ExternalResources'] = {'m_Source': c['source'], 'm_Offset': c['offset'], 'm_Size': c['size']}
    v['Width'], v['Height'] = v['m_ProxyWidth'], v['m_ProxyHeight'] = c['width'], c['height']
    v['m_FrameRate'], v['m_FrameCount'] = float(c['fps']), c['frames']
    v['m_AudioChannelCount'], v['m_AudioSampleRate'], v['m_AudioLanguage'] = [], [], []


def render_texture(ctx, v):
    if v['m_ColorFormat'] not in (0, 7):  # ARGB32, Default
        ctx.note(f"RenderTexture {v['m_Name']}: colour format {v['m_ColorFormat']} written as RGBA8")
    v['m_ColorFormat'] = 8  # GraphicsFormat.R8G8B8A8_UNorm
    v['m_DepthStencilFormat'] = {0: 0, 1: 90, 2: 92}.get(v.pop('m_DepthFormat'), 0)
    v['m_MipCount'] = -1


def director(ctx, v):
    v['m_ExposedReferences']['m_References'] = [
        (dict(k, id=str(k['id'])) if isinstance(k, dict) else str(k), x)
        for k, x in v['m_ExposedReferences']['m_References']]


RULES = {'Shader': shader.convert, 'Sprite': sprite, 'Mesh': mesh, 'Rigidbody2D': damping, 'Rigidbody': damping, 'HingeJoint2D': hinge2d,
         'DistanceJoint2D': joint2d, 'Material': material, 'AnimationClip': animation_clip,
         'AnimatorController': animator_controller, 'ParticleSystem': particle_system, 'TimeManager': time_manager,
         'BuildSettings': build_settings, 'QualitySettings': quality, 'Physics2DSettings': physics2d,
         'PhysicsManager': physics3d, 'RenderTexture': render_texture, 'CustomRenderTexture': render_texture,
         'PlayableDirector': director, 'AudioManager': audio_manager, 'VideoClip': video_clip}
RULES.update({k: collider2d for k in ('BoxCollider2D', 'PolygonCollider2D', 'CircleCollider2D', 'CapsuleCollider2D')})
RULES.update({k: renderer for k in ('SpriteRenderer', 'MeshRenderer', 'ParticleSystemRenderer', 'SpriteMask', 'TrailRenderer')})
# Converted elsewhere: copied as they are for now, and counted in the report.


# ---- MonoBehaviours -------------------------------------------------------------------------------------------------

def script_key(ctx, sf, raw):
    """'assembly:namespace.class' of a MonoBehaviour's script, or None if the reference leads nowhere."""
    fid, pid = struct.unpack_from('<iq', raw, 16)
    f = sf.name if fid == 0 else sf.externals[fid - 1].path if fid <= len(sf.externals) else ''
    return ctx.scripts.get((f.split('/')[-1].lower(), pid))


def monobehaviour(ctx, sf, raw, defaults):
    """Script data as Unity 6 lays it out for the retargeted assemblies; the same bytes where the layout is unchanged."""
    key = script_key(ctx, sf, raw)
    old, new = (ctx.layouts.old(key), ctx.layouts.new(key)) if key else (None, None)
    if old is None or new is None:
        ctx.note(f'MonoBehaviour copied, no layout: {key}')
        return raw
    try:
        v = values.read(old, raw)  # raises unless the layout consumes exactly these bytes
    except Exception:
        if len(raw) != HEADER_ONLY:
            raise
        # An abstract class: 2017.4 wrote no fields, and neither version can create it.
        ctx.note(f'MonoBehaviour copied, header only: {key}')
        return raw
    if ctx.layouts.same(key):
        ctx.note('MonoBehaviour unchanged')
        return raw
    miss = set()
    data = values.write(values.fit(v, new, defaults, key, missing=miss), new)
    values.read(new, data)
    for p in miss:
        ctx.missing[key][p] += 1
    ctx.note('MonoBehaviour converted')
    return data


HEADER_ONLY = 32  # m_GameObject 12, m_Enabled 4, m_Script 12, an empty m_Name 4
