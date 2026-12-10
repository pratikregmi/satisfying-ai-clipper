import ipaddress
import mimetypes
import os
import re
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from backend.app.core.config import settings


MAX_DOWNLOAD_SIZE = settings.max_upload_bytes
SIZE_LIMIT_TEXT = f"{MAX_DOWNLOAD_SIZE / 1024 ** 3:g} GB"
MAX_REDIRECTS = 5

ALLOWED_EXTENSIONS = settings.allowed_video_extensions


def validate_download_url(url: str) -> str:
    """Validate an authorized public HTTPS video URL."""

    parsed = urlparse(url.strip())

    if parsed.scheme != "https":
        raise ValueError("Only HTTPS download URLs are accepted.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid download URL.")

    hostname = parsed.hostname.lower()

    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("Local URLs are not allowed.")

    try:
        addresses = socket.getaddrinfo(
            hostname,
            parsed.port or 443,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise ValueError("Could not resolve download host.") from exc

    if not addresses:
        raise ValueError("Download host has no valid IP address.")

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global:
            raise ValueError(
                "Private or non-public download hosts are not allowed."
            )

    return url.strip()


def _get_file_extension(url: str, content_type: str) -> str:
    path_extension = Path(urlparse(url).path).suffix.lower()

    if path_extension in ALLOWED_EXTENSIONS:
        return path_extension

    guessed_extension = mimetypes.guess_extension(
        content_type.split(";")[0].strip()
    )

    if guessed_extension in ALLOWED_EXTENSIONS:
        return guessed_extension

    return ".mp4"



YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}


def _validate_youtube_url(url: str) -> str:
    """Accept only HTTPS URLs on explicitly approved YouTube hosts."""

    parsed = urlparse(url.strip())

    if parsed.scheme != "https":
        raise ValueError("YouTube URLs must use HTTPS.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid YouTube URL.")

    hostname = parsed.hostname.lower().rstrip(".")

    if hostname not in YOUTUBE_HOSTS:
        raise ValueError("Only supported YouTube domains are accepted.")

    try:
        if parsed.port not in (None, 443):
            raise ValueError("Non-standard YouTube URL ports are not allowed.")
    except ValueError as exc:
        raise ValueError("Invalid YouTube URL port.") from exc

    try:
        addresses = socket.getaddrinfo(
            hostname,
            443,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise ValueError("Could not resolve YouTube host.") from exc

    if not addresses:
        raise ValueError("YouTube host has no valid IP address.")

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global:
            raise ValueError("YouTube host resolved to a non-public address.")

    return url.strip()


def youtube_error_message(stderr: str | None) -> str:
    """yt-dlp's own reason for a failed download, without the command line."""
    errors = [
        line.removeprefix("ERROR:").strip()
        for line in (stderr or "").splitlines()
        if line.startswith("ERROR:")
    ]
    if not errors:
        return "YouTube download failed. Check the link and try again."
    # "[youtube] abc123: Video unavailable" -> "Video unavailable"
    reason = re.sub(r"^\[[^\]]+\]\s*[\w-]+:\s*", "", errors[-1])
    return f"YouTube download failed: {reason[:300]}"


def _download_youtube_video(
    url: str,
    destination_dir: Path,
) -> Path:
    """Download one YouTube video without re-encoding its streams."""

    url = _validate_youtube_url(url)

    destination_dir = Path(destination_dir).resolve()
    destination_dir.mkdir(parents=True, exist_ok=True)

    # Keep all intermediate files isolated and remove them on every exit.
    with tempfile.TemporaryDirectory(
        prefix=".yt-dlp-",
        dir=destination_dir,
    ) as temporary_directory:
        temporary_dir = Path(temporary_directory)

        output_template = str(
            temporary_dir / "%(id)s.%(ext)s"
        )

        command = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-playlist",
            "--no-warnings",
            "--no-progress",
            "--quiet",
            "--no-simulate",
            "--socket-timeout", "30",
            "--max-filesize", str(MAX_DOWNLOAD_SIZE),
            "--format",
            "bestvideo[height<=1440]+bestaudio/best[height<=1440]",
            "--merge-output-format", "mkv",
            "--output", output_template,
            "--print", "after_move:filepath",
            url,
        ]

        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=7200,
                check=True,
            )
        except subprocess.CalledProcessError as error:
            raise ValueError(youtube_error_message(error.stderr)) from error
        except subprocess.TimeoutExpired as error:
            raise ValueError("The YouTube download took over 2 hours and was stopped.") from error

        printed_paths = [
            line.strip()
            for line in completed.stdout.splitlines()
            if line.strip()
        ]

        if not printed_paths:
            raise ValueError(
                "yt-dlp completed without reporting the downloaded file."
            )

        downloaded_path = Path(printed_paths[-1]).resolve()

        # Do not accept paths outside this download's temporary directory.
        if downloaded_path.parent != temporary_dir.resolve():
            raise ValueError(
                "yt-dlp returned an unexpected output location."
            )

        if (
            not downloaded_path.is_file()
            or downloaded_path.stat().st_size == 0
        ):
            raise ValueError("YouTube download is missing or empty.")

        file_size = downloaded_path.stat().st_size

        if file_size > MAX_DOWNLOAD_SIZE:
            raise ValueError(
                f"Downloaded YouTube video exceeds the {SIZE_LIMIT_TEXT} limit."
            )

        extension = downloaded_path.suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            raise ValueError(
                f"Unsupported YouTube download format: {extension}"
            )

        # Atomic, no-overwrite transfer into the permanent source directory.
        destination = (
            destination_dir / f"{uuid.uuid4().hex}{extension}"
        )

        os.link(downloaded_path, destination)

        return destination


def download_video(
    url: str,
    destination_dir: Path,
) -> Path:
    """
    Download an authorized direct HTTPS video or a supported
    YouTube video into the caller-supplied video-specific directory.
    """

    parsed_url = urlparse(url.strip())
    hostname = (parsed_url.hostname or "").lower().rstrip(".")

    if hostname in YOUTUBE_HOSTS:
        return _download_youtube_video(url, destination_dir)

    destination_dir = Path(destination_dir).resolve()
    destination_dir.mkdir(parents=True, exist_ok=True)

    current_url = validate_download_url(url)

    for redirect_number in range(MAX_REDIRECTS + 1):
        current_url = validate_download_url(current_url)

        with httpx.stream(
            "GET",
            current_url,
            follow_redirects=False,
            timeout=httpx.Timeout(30.0, read=120.0),
            trust_env=False,
        ) as response:

            if response.status_code in {301, 302, 303, 307, 308}:
                if redirect_number == MAX_REDIRECTS:
                    raise ValueError("Too many download redirects.")

                location = response.headers.get("location")

                if not location:
                    raise ValueError("Invalid redirect response.")

                current_url = urljoin(current_url, location)
                continue

            response.raise_for_status()

            content_type = response.headers.get(
                "content-type", ""
            ).lower()

            if not (
                content_type.startswith("video/")
                or "application/octet-stream" in content_type
            ):
                raise ValueError(
                    f"URL did not return a video file: {content_type}"
                )

            content_length = response.headers.get("content-length")

            if content_length:
                try:
                    declared_size = int(content_length)
                except ValueError as error:
                    raise ValueError(
                        "Invalid download content length."
                    ) from error

                if declared_size > MAX_DOWNLOAD_SIZE:
                    raise ValueError(
                        f"Video exceeds the {SIZE_LIMIT_TEXT} download limit."
                    )

            extension = _get_file_extension(
                current_url,
                content_type,
            )

            destination = (
                destination_dir / f"{uuid.uuid4().hex}{extension}"
            )

            downloaded = 0

            try:
                with destination.open("wb") as output:
                    for chunk in response.iter_bytes(
                        chunk_size=1024 * 1024
                    ):
                        if not chunk:
                            continue

                        downloaded += len(chunk)

                        if downloaded > MAX_DOWNLOAD_SIZE:
                            raise ValueError(
                                f"Video exceeds the {SIZE_LIMIT_TEXT} download limit."
                            )

                        output.write(chunk)

                if downloaded == 0:
                    raise ValueError("Downloaded file is empty.")

                return destination

            except Exception:
                destination.unlink(missing_ok=True)
                raise

    raise ValueError("Could not download the video.")
