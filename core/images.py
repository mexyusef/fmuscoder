"""Image attachment support for multimodal LLMs.

Supports:
- Pasting images from clipboard (Ctrl+M)
- Removing last image (Ctrl+N)
- Visual indicators for attached images
- Model capability checking
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    pass

logger = structlog.get_logger()


# Models that support vision/images
VISION_MODELS = {
    # Google Gemini
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
    "gemini-1.5-pro",
    "gemini-1.5-flash",
    # OpenAI
    "gpt-4o",
    "gpt-4o-mini",
    "gpt-4-turbo",
    "gpt-4-vision-preview",
    # Anthropic
    "claude-3-5-sonnet",
    "claude-3-5-haiku",
    "claude-3-opus",
    "claude-3-sonnet",
    "claude-3-haiku",
    # Groq
    "llama-3.2-11b-vision",
    "llama-3.2-90b-vision",
    # DeepSeek
    "deepseek-vl",
    # Others
    "qwen-vl",
    "cogvlm",
}


def supports_vision(model: str) -> bool:
    """Check if a model supports vision/images.

    Args:
        model: Model name

    Returns:
        True if model supports images
    """
    model_lower = model.lower()

    # Check exact match
    if model_lower in VISION_MODELS:
        return True

    # Check partial match (e.g., gemini-2.5-flash-1234)
    for vision_model in VISION_MODELS:
        if vision_model in model_lower:
            return True

    # Check common vision keywords
    vision_keywords = ["vision", "vl", "multimodal", "image"]
    for keyword in vision_keywords:
        if keyword in model_lower:
            return True

    return False


@dataclass
class ImageAttachment:
    """An attached image."""

    data: str  # Base64 encoded image data
    mime_type: str  # e.g., "image/png"
    filename: str | None = None
    width: int | None = None
    height: int | None = None

    def to_content_block(self) -> dict:
        """Convert to LLM API content block format.

        Returns:
            Dict in format for LLM API
        """
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": self.mime_type,
                "data": self.data,
            },
        }

    def to_openai_format(self) -> dict:
        """Convert to OpenAI format.

        Returns:
            Dict in OpenAI image_url format
        """
        return {
            "type": "image_url",
            "image_url": {
                "url": f"data:{self.mime_type};base64,{self.data}",
            },
        }

    def to_google_format(self) -> dict:
        """Convert to Google Gemini format.

        Returns:
            Dict in Gemini format
        """
        return {
            "mime_type": self.mime_type,
            "data": self.data,
        }


@dataclass
class ImageManager:
    """Manages image attachments for a chat session."""

    images: list[ImageAttachment] = field(default_factory=list)
    max_images: int = 10
    max_size_mb: float = 20.0

    def add(self, image: ImageAttachment) -> bool:
        """Add an image attachment.

        Args:
            image: Image to add

        Returns:
            True if added successfully
        """
        if len(self.images) >= self.max_images:
            logger.warning(f"Maximum images ({self.max_images}) reached")
            return False

        # Check size
        size_mb = len(image.data) * 3 / 4 / 1024 / 1024  # Base64 is ~33% larger
        if size_mb > self.max_size_mb:
            logger.warning(f"Image too large: {size_mb:.1f}MB > {self.max_size_mb}MB")
            return False

        self.images.append(image)
        return True

    def remove_last(self) -> ImageAttachment | None:
        """Remove and return the last image.

        Returns:
            Removed image or None if empty
        """
        if self.images:
            return self.images.pop()
        return None

    def clear(self) -> None:
        """Clear all images."""
        self.images.clear()

    def count(self) -> int:
        """Get number of attached images."""
        return len(self.images)

    def is_empty(self) -> bool:
        """Check if no images attached."""
        return len(self.images) == 0

    def get_indicator(self) -> str:
        """Get visual indicator string for attached images.

        Returns:
            String like "📷3" or empty if no images
        """
        if not self.images:
            return ""
        return f"📷{len(self.images)}"

    def get_detailed_indicator(self) -> str:
        """Get detailed indicator showing all images.

        Returns:
            String like "[📷1] [📷2] [📷3]"
        """
        if not self.images:
            return ""
        return " ".join(f"[📷{i+1}]" for i in range(len(self.images)))

    def to_message_content(self, provider: str) -> list[dict]:
        """Convert all images to message content format.

        Args:
            provider: Provider name (openai, anthropic, google)

        Returns:
            List of content blocks
        """
        content = []

        for image in self.images:
            if provider == "anthropic":
                content.append(image.to_content_block())
            elif provider == "google":
                google_format = image.to_google_format()
                content.append({
                    "type": "image",
                    "mime_type": google_format["mime_type"],
                    "data": google_format["data"],
                })
            else:
                # OpenAI format (also works for Groq, DeepSeek, etc.)
                content.append(image.to_openai_format())

        return content


def read_image_from_clipboard() -> ImageAttachment | None:
    """Read an image from the system clipboard.

    Returns:
        ImageAttachment or None if no image in clipboard
    """
    system = sys.platform

    if system == "darwin":
        # macOS - use pngpaste or osascript
        return _read_clipboard_macos()
    elif system == "win32":
        # Windows - use PowerShell
        return _read_clipboard_windows()
    elif system.startswith("linux"):
        # Linux - use xclip or wl-paste
        return _read_clipboard_linux()
    else:
        logger.warning(f"Unsupported platform for clipboard: {system}")
        return None


def _read_clipboard_macos() -> ImageAttachment | None:
    """Read image from macOS clipboard."""
    try:
        # Try using osascript to get image
        result = subprocess.run(
            [
                "osascript",
                "-e",
                'get the clipboard as «class PNGf»',
            ],
            capture_output=True,
        )

        if result.returncode == 0 and result.stdout:
            # The result is raw PNG data
            data = base64.b64encode(result.stdout).decode("utf-8")
            return ImageAttachment(
                data=data,
                mime_type="image/png",
                filename="clipboard.png",
            )

        # Alternative: try pngpaste if installed
        result = subprocess.run(
            ["pngpaste", "-"],
            capture_output=True,
        )

        if result.returncode == 0 and result.stdout:
            data = base64.b64encode(result.stdout).decode("utf-8")
            return ImageAttachment(
                data=data,
                mime_type="image/png",
                filename="clipboard.png",
            )

    except FileNotFoundError:
        logger.debug("pngpaste not installed, trying alternative method")
    except Exception as e:
        logger.error(f"Failed to read clipboard on macOS: {e}")

    return None


def _read_clipboard_windows() -> ImageAttachment | None:
    """Read image from Windows clipboard."""
    try:
        # Use PowerShell to get image from clipboard
        ps_script = """
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        
        $img = [Windows.Forms.Clipboard]::GetImage()
        if ($img -ne $null) {
            $ms = New-Object System.IO.MemoryStream
            $img.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
            [Convert]::ToBase64String($ms.ToArray())
        }
        """

        result = subprocess.run(
            ["powershell", "-Command", ps_script],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0 and result.stdout.strip():
            data = result.stdout.strip()
            return ImageAttachment(
                data=data,
                mime_type="image/png",
                filename="clipboard.png",
            )

    except Exception as e:
        logger.error(f"Failed to read clipboard on Windows: {e}")

    return None


def _read_clipboard_linux() -> ImageAttachment | None:
    """Read image from Linux clipboard."""
    try:
        # Try wl-paste first (Wayland)
        if os.environ.get("WAYLAND_DISPLAY"):
            result = subprocess.run(
                ["wl-paste", "-t", "image/png"],
                capture_output=True,
            )

            if result.returncode == 0 and result.stdout:
                data = base64.b64encode(result.stdout).decode("utf-8")
                return ImageAttachment(
                    data=data,
                    mime_type="image/png",
                    filename="clipboard.png",
                )

        # Try xclip (X11)
        result = subprocess.run(
            ["xclip", "-selection", "clipboard", "-t", "image/png", "-o"],
            capture_output=True,
        )

        if result.returncode == 0 and result.stdout:
            data = base64.b64encode(result.stdout).decode("utf-8")
            return ImageAttachment(
                data=data,
                mime_type="image/png",
                filename="clipboard.png",
            )

    except FileNotFoundError:
        logger.debug("xclip/wl-paste not installed")
    except Exception as e:
        logger.error(f"Failed to read clipboard on Linux: {e}")

    return None


def read_image_from_file(filepath: str) -> ImageAttachment | None:
    """Read an image from a file.

    Args:
        filepath: Path to image file

    Returns:
        ImageAttachment or None if failed
    """
    try:
        path = Path(filepath)

        if not path.exists():
            logger.error(f"File not found: {filepath}")
            return None

        # Determine MIME type
        suffix = path.suffix.lower()
        mime_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".bmp": "image/bmp",
        }

        mime_type = mime_map.get(suffix)
        if not mime_type:
            logger.error(f"Unsupported image format: {suffix}")
            return None

        # Read and encode
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("utf-8")

        return ImageAttachment(
            data=data,
            mime_type=mime_type,
            filename=path.name,
        )

    except Exception as e:
        logger.error(f"Failed to read image file: {e}")
        return None