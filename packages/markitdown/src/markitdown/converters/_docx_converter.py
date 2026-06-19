import sys
import io
from warnings import warn

from typing import BinaryIO, Any, Dict

from ._html_converter import HtmlConverter
from ..converter_utils.docx.pre_process import pre_process_docx
from .._base_converter import DocumentConverterResult
from .._stream_info import StreamInfo
from .._exceptions import MissingDependencyException, MISSING_DEPENDENCY_MESSAGE

# Try loading optional (but in this case, required) dependencies
# Save reporting of any exceptions for later
_dependency_exc_info = None
try:
    import mammoth

except ImportError:
    # Preserve the error and stack trace for later
    _dependency_exc_info = sys.exc_info()


_CONTENT_TYPE_TO_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/bmp": "bmp",
    "image/tiff": "tiff",
    "image/svg+xml": "svg",
}


def _content_type_to_ext(content_type: str) -> str:
    return _CONTENT_TYPE_TO_EXT.get(content_type.lower(), content_type.split("/")[-1])


ACCEPTED_MIME_TYPE_PREFIXES = [
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
]

ACCEPTED_FILE_EXTENSIONS = [".docx"]


class DocxConverter(HtmlConverter):
    """
    Converts DOCX files to Markdown. Style information (e.g.m headings) and tables are preserved where possible.
    """

    def __init__(self):
        super().__init__()
        self._html_converter = HtmlConverter()

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()

        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True

        for prefix in ACCEPTED_MIME_TYPE_PREFIXES:
            if mimetype.startswith(prefix):
                return True

        return False

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> DocumentConverterResult:
        # Check: the dependencies
        if _dependency_exc_info is not None:
            raise MissingDependencyException(
                MISSING_DEPENDENCY_MESSAGE.format(
                    converter=type(self).__name__,
                    extension=".docx",
                    feature="docx",
                )
            ) from _dependency_exc_info[
                1
            ].with_traceback(  # type: ignore[union-attr]
                _dependency_exc_info[2]
            )

        style_map = kwargs.get("style_map", None)
        pre_process_stream = pre_process_docx(file_stream)

        if kwargs.get("keep_data_uris", False):
            # Embed images as base64 data URIs
            html = mammoth.convert_to_html(pre_process_stream, style_map=style_map).value
            return self._html_converter.convert_string(html, **kwargs)

        # Extract images into a dict; use relative filenames in the markdown
        images: Dict[str, bytes] = {}
        image_counter = [0]

        def _collect_image(image):
            with image.open() as img_stream:
                img_bytes = img_stream.read()
            content_type = image.content_type or "image/png"
            ext = _content_type_to_ext(content_type)
            filename = f"image{image_counter[0]:03d}.{ext}"
            image_counter[0] += 1
            images[filename] = img_bytes
            return {"src": filename}

        html = mammoth.convert_to_html(
            pre_process_stream,
            style_map=style_map,
            convert_image=mammoth.images.img_element(_collect_image),
        ).value
        result = self._html_converter.convert_string(html, **kwargs)
        result.images = images
        return result
