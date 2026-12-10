from backend.app.services.downloader import youtube_error_message


def test_youtube_error_is_short_and_readable():
    stderr = (
        "WARNING: something minor\n"
        "ERROR: [youtube] xxxxxxxxxxx: Video unavailable. This video is private\n"
    )
    assert youtube_error_message(stderr) == (
        "YouTube download failed: Video unavailable. This video is private"
    )


def test_youtube_error_without_details():
    assert youtube_error_message("") == (
        "YouTube download failed. Check the link and try again."
    )
    assert "Check the link" in youtube_error_message(None)
