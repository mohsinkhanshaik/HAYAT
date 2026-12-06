"""Manual local image inspection and duplicate checks; no biometric search."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import re

from app.tools.registry import ToolRegistry

_CONTROLS = ContextVar('local_image_controls', default=None)


@contextmanager
def image_tool_controls(*, check=None):
    previous = _CONTROLS.get()
    def guard():
        for callback in (previous, check):
            if callback is not None and callback() is False:
                raise InterruptedError('Local image operation cancelled.')
    token = _CONTROLS.set(guard)
    try:
        yield
    finally:
        _CONTROLS.reset(token)


#: "Remove the background from the image "D:\\shop\\product.png" and save it with a transparent background": the image
#: named in quotes or by its file name; "save it as "cut.png"" names the copy. Background noise, apps or tasks are not
#: pictures, so an image file has to be named.
_IMAGE_FILE = r'(?:"([^"\r\n]+?\.(?:png|jpe?g|webp|bmp|gif|tiff?))"|\x27([^\x27\r\n]+?\.(?:png|jpe?g|webp|bmp|gif|tiff?))\x27|' \
              r'((?:[a-z]:[\\/])?[\w.\\/-]*\w\.(?:png|jpe?g|webp|bmp|gif|tiff?))\b)'
_WITHIN = r'(?:[^.?!]|\.(?=\w))'          # within one sentence: a dot inside a file name does not end it
_REMOVE_BACKGROUND = re.compile(
    rf'(?i)\b(?:remove|delete|erase|cut\s+out|take\s+out|get\s+rid\s+of|strip|drop|clear)\b{_WITHIN}{{0,30}}?\bbackground\b')
_TRANSPARENT_BACKGROUND = re.compile(
    rf'(?i)\bmake\b{_WITHIN}{{0,30}}?\bbackground\b{_WITHIN}{{0,40}}?\btransparent\b|\btransparent\s+background\b')
#: A new picture asked for: "Using Python, create a 256 by 256 PNG at icon.png ... on a transparent background" names a
#: file that does not exist yet, and was taken for a background to remove (red-team audit W04, live 2026-11-29). The
#: kind of picture is a word of its own, not the end of a file name ("logo.png").
_NEW_PICTURE = re.compile(
    rf'(?i)\b(?:create|make|draw|generate|render|paint|produce|design|build|sketch)\b(?:\s+(?:me|us))?\s+'
    rf'(?:a|an|one|new|some|\d+)\b{_WITHIN}{{0,60}}?(?<![.\w])(?:png|jpe?g|webp|gif|images?|pictures?|icons?|'
    rf'logos?|graphics?|drawings?|sprites?|illustrations?|banners?|badges?|emojis?|avatars?|thumbnails?)\b')
_SAVE_AS = re.compile(r'(?i)\bsave\s+(?:it|that|the\s+(?:result|copy|new\s+one))?\s*(?:as|to|in(?:to)?)\s+' + _IMAGE_FILE)


def background_request(text):
    """The arguments for making a named image's plain background transparent, or None."""
    value = str(text or '').strip()
    # "How do I remove the background from x.png?" asks for advice; "Can you remove ..." asks for it to be done.
    if len(value) > 1000 or re.match(r'(?i)^\W*(?:how|why|what)\b.*\?\s*$', value):
        return None
    # "Remove the background" is always about a picture he has. "On a transparent background" is that only when no new
    # picture is being made.
    if not _REMOVE_BACKGROUND.search(value) and (not _TRANSPARENT_BACKGROUND.search(value)
                                                 or _NEW_PICTURE.search(value)):
        return None
    saved = _SAVE_AS.search(value)
    rest = value[:saved.start()] + value[saved.end():] if saved else value
    found = re.search(r'(?i)' + _IMAGE_FILE, rest)
    if not found:
        return None
    arguments = {'path': next(group for group in found.groups() if group)}
    if saved:
        arguments['output'] = next(group for group in saved.groups() if group)
    return arguments


def local_image_request(text):
    value = str(text or '').strip()
    if len(value) > 4500:
        return None
    if re.fullmatch(r'(?i)(?:please )?(?:check local image toolkit|local image toolkit status)[.!?]?', value):
        return 'local_image_toolkit_status', {}
    if (background := background_request(value)) is not None:
        return 'local_image_remove_background', background
    quoted = r'(?:"([^"\r\n]+)"|\x27([^\x27\r\n]+)\x27)'
    pair = re.fullmatch(r'(?i)(?:please )?compare local images ' + quoted + r' and ' + quoted + r'[.!?]?', value)
    if pair:
        return 'local_image_compare', {'path': pair.group(1) or pair.group(2), 'other': pair.group(3) or pair.group(4)}
    single = re.fullmatch(r'(?i)(?:please )?(?:inspect|check|analyze) (?:the )?local image ' + quoted + r'[.!?]?', value)
    if single:
        return 'local_image_inspect', {'path': single.group(1) or single.group(2)}
    return None


def direct_image_tool_plan(text, names):
    request = local_image_request(text)
    if request is None or request[0] not in names:
        return None
    description = ('Make the plain background of the named image transparent, in a new PNG beside it (the original is '
                   'kept).' if request[0] == 'local_image_remove_background' else
                   'Read the explicitly selected local image data without network access or identity matching.')
    return [{'description': description, 'tool': request[0], 'arguments': request[1], 'expected': {'type': 'tool_success'},
             'max_retries': 0}]


def register_local_image_tools(registry: ToolRegistry):
    def call_guard():
        ticket, control = registry.interlock.ticket(), _CONTROLS.get()
        def check():
            registry.interlock.check(ticket)
            if control is not None:
                control()
        return check

    def path_allowed(path):
        if (not isinstance(path, str) or path.startswith(('\\\\', '//')) or '://' in path
                or re.match(r'(?i)^(?:file|smb|data|https?|ftp):', path)):
            raise ValueError('Choose a local image file; URLs and network shares are not supported.')
        return registry.permissions.validate_project_path(path, write=False)

    def inspect(path):
        from app.perception.image_tools import inspect_image
        check = call_guard()
        check()
        result = inspect_image(path_allowed(path), check=check)
        check()
        return result

    def compare(path, other):
        from app.perception.image_tools import compare_images
        from app.safety.permissions import PermissionDecision
        check = call_guard()
        check()
        permission = registry.permissions.check('filesystem_read', {'path': other})
        if (permission.decision is PermissionDecision.DENY or not registry._authorize(
                registry.get('local_image_compare'), 'local_image_compare', permission, {'path': other})):
            raise PermissionError('Reading the second image was not authorized.')
        result = compare_images(path_allowed(path), path_allowed(other), check=check)
        check()
        return result

    def status():
        from app.perception.image_tools import toolkit_status
        check = call_guard()
        check()
        result = toolkit_status()
        check()
        return result

    def remove_background(path, output=None):
        from pathlib import Path

        from app.perception.background_removal import output_for, remove_background as cut
        check = call_guard()
        check()
        source = path_allowed(path)
        if output:
            path_allowed(output)                        # a local file, not a URL or a share
            target = registry.permissions.validate_project_path(output, write=True)
        else:
            target = registry.permissions.validate_project_path(str(output_for(Path(source))), write=True)
        if Path(target).suffix.lower() != '.png':
            raise ValueError('A transparent background needs a PNG: name the copy with .png.')
        result = cut(Path(source), Path(target))
        check()
        return result

    image_path = {'type': 'string', 'minLength': 1, 'maxLength': 2048}
    registry.register('local_image_inspect',
        'Inspect one explicitly selected local image using Pillow/OpenCV and ExifRead: dimensions, file hash, '
        'technical metadata and image-quality heuristics. GPS, owner names, serials and arbitrary EXIF are omitted. '
        'Read only; no network, face identification, gallery access or authenticity guarantee.',
        {'type': 'object', 'properties': {'path': image_path}, 'required': ['path'], 'additionalProperties': False},
        'low', 'filesystem_read', inspect)
    registry.register('local_image_compare',
        'Compare two explicitly selected local image files: byte equality, orientation-normalized pixel equality, '
        'and ImageHash pHash/dHash Hamming distances. Image resemblance is not facial identity or a match probability. '
        'No web search, enrollment, file write or camera activation.',
        {'type': 'object', 'properties': {'path': image_path, 'other': image_path},
         'required': ['path', 'other'], 'additionalProperties': False},
        'low', 'filesystem_read', compare)
    registry.register('local_image_toolkit_status',
        'Report local Pillow/OpenCV/ImageHash/ExifRead toolkit versions, availability and project-folder setup. '
        'Does not download/install anything, read owner images or open the enrolled-face gallery.',
        {'type': 'object', 'properties': {}, 'required': [], 'additionalProperties': False},
        'low', 'system_read', status)
    registry.register('local_image_remove_background',
        'Make the plain background of one named local image transparent and save the result as a new PNG beside it '
        '(or as `output`); the original is never changed. Works on a plain or nearly plain backdrop (product shots, '
        'logos, drawings, screenshots); a busy background is refused with the reason. On this computer, no model.',
        {'type': 'object', 'properties': {'path': image_path, 'output': image_path}, 'required': ['path'],
         'additionalProperties': False},
        'medium', 'filesystem_write_project', remove_background)
