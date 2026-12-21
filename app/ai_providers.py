"""Independent API profiles. A stored key is only usable at its original endpoint."""
import ctypes
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler

DEEPSEEK = ('https://api.deepseek.com/chat/completions', 'https://api.deepseek.com/v1/chat/completions')
QWEN = 'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions'
PROVIDERS = {'deepseek': ('DeepSeek', DEEPSEEK[0], 'deepseek-flash'),
             'qwen': ('千问', QWEN, 'qwen-plus'),
             'custom': ('自定义', '', '')}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class _Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.c_void_p)]


def _dpapi(raw, *, encrypt=False):
    if os.name != 'nt':
        raise OSError('Windows DPAPI unavailable')
    buffer = ctypes.create_string_buffer(raw)
    source = _Blob(len(raw), ctypes.addressof(buffer))
    out = _Blob()
    api = ctypes.windll.crypt32
    function = api.CryptProtectData if encrypt else api.CryptUnprotectData
    # Current Windows user, CRYPTPROTECT_UI_FORBIDDEN. No machine-wide fallback.
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError('DPAPI operation failed')
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


def service_for(endpoint):
    if endpoint.rstrip('/') in DEEPSEEK:
        return 'deepseek'
    if endpoint.rstrip('/') == QWEN:
        return 'qwen'
    return 'custom'


def valid_endpoint(endpoint):
    try:
        parts = urlsplit(endpoint)
        return (endpoint.startswith('https://') and bool(parts.hostname)
                and parts.username is None and not parts.fragment
                and parts.port != 0 and '\\' not in endpoint
                and not any(c.isspace() or ord(c) < 32 for c in endpoint))
    except ValueError:
        return False


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _legacy_service(data):
    return service_for(_text(data.get('ai_endpoint', DEEPSEEK[0])))


def _external_qwen():
    # Earlier builds used PowerShell ConvertFrom-SecureString under this account.
    folder = os.environ.get('LOCALAPPDATA')
    if not folder:
        return {}
    path = Path(folder) / 'WatchingTogether' / 'ai' / 'qwen.json'
    try:
        source = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {}
    if not isinstance(source, dict) or source.get('endpoint') != QWEN:
        raise ValueError('Invalid Qwen profile')
    raw = _dpapi(bytes.fromhex(_text(source.get('api_key_dpapi'))))
    return {'api_key': raw.decode('utf-16-le').strip(), 'model': _text(source.get('model')) or PROVIDERS['qwen'][2]}


def profile(data, provider=None):
    legacy = _legacy_service(data)
    if provider is None:
        name = _text(data.get('ai_provider'))
        provider = name if name in PROVIDERS else legacy
    if provider not in PROVIDERS:
        raise ValueError('请选择支持的服务商。')
    _, endpoint, model = PROVIDERS[provider]
    result = dict(provider=provider, endpoint=endpoint, model=model, api_key='', key_error=False)
    slot = 'ai_profile_' + provider
    try:
        if slot in data:
            stored = data[slot]
            if not isinstance(stored, dict):
                raise ValueError()
            address = _text(stored.get('endpoint'))
            if not valid_endpoint(address) or service_for(address) != provider:
                raise ValueError()
            result.update(endpoint=address, model=_text(stored.get('model')) or model)
            if stored.get('key_dpapi'):
                packed = _dpapi(bytes.fromhex(_text(stored['key_dpapi'])))
                bound, key = json.loads(packed.decode('utf-8'))
                if bound != address or not _text(key):
                    raise ValueError()
                result['api_key'] = key
        elif provider == legacy and ('ai_api_key' in data or 'ai_endpoint' in data):
            address = _text(data.get('ai_endpoint', endpoint))
            if not valid_endpoint(address):
                raise ValueError()
            result.update(endpoint=address, model=_text(data.get('ai_model')) or model,
                          api_key=_text(data.get('ai_api_key')))
        elif provider == 'qwen':
            result.update(_external_qwen())
    except (OSError, ValueError, TypeError):
        result['key_error'] = True
    return result


def profile_changes(data, current, endpoint, model, api_key=None):
    """Return one atomic config update. None keeps the saved key at this address only."""
    provider = current['provider']
    if not valid_endpoint(endpoint) or service_for(endpoint) != provider:
        raise ValueError('请使用对应服务的 HTTPS 接口。官方地址请直接选择 DeepSeek 或千问。')
    model = model or PROVIDERS[provider][2]
    if not model:
        raise ValueError('请填写自定义模型名称。')
    if api_key is None:
        if current['key_error']:
            raise ValueError('无法读取原来的密钥，请在当前 Windows 账户重新填写。')
        if endpoint != current['endpoint']:
            raise ValueError('更改接口地址后，请为新地址重新填写 API Key。')
        api_key = current['api_key']
    slot = 'ai_profile_' + provider
    stored = {'endpoint': endpoint, 'model': model}
    if api_key:
        if (slot in data and current['api_key'] == api_key and current['endpoint'] == endpoint):
            stored['key_dpapi'] = data[slot]['key_dpapi']
        else:
            raw = json.dumps([endpoint, api_key]).encode('utf-8')
            encrypted = _dpapi(raw, encrypt=True)
            if _dpapi(encrypted) != raw:
                raise OSError('DPAPI verification failed')
            stored['key_dpapi'] = encrypted.hex()
    changes = {slot: stored, 'ai_provider': provider}
    # Only retire the old single key when committing its own replacement.
    if _legacy_service(data) == provider and data.get('ai_api_key'):
        changes['ai_api_key'] = ''
    return changes
