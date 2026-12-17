"""System automation tests: allowlist enforcement and safe launching."""

from __future__ import annotations

import pytest

from config import Config
from src.automation.system_tasks import (
    AppLaunchError,
    LaunchResult,
    SystemTasks,
    UnsupportedAppError,
)


class FakePopen:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, argv, *args, **kwargs):
        self.calls.append((argv, kwargs))
        if self.error is not None:
            raise self.error
        return object()


class FakeBrowser:
    def __init__(self, opened=True):
        self.opened_flag = opened
        self.urls = []

    def open(self, url, new=0, autoraise=True):
        self.urls.append(url)
        return self.opened_flag


def make_tasks(platform_name="Windows", popen=None, browser=None):
    return SystemTasks(
        platform_name=platform_name,
        popen=popen or FakePopen(),
        browser=browser or FakeBrowser(),
    )


def test_unknown_app_is_rejected():
    tasks = make_tasks()
    with pytest.raises(UnsupportedAppError):
        tasks.launch_app("disk formatter")


def test_empty_key_is_rejected():
    tasks = make_tasks()
    with pytest.raises(UnsupportedAppError):
        tasks.launch_app("")


def test_notepad_windows_argv():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    result = tasks.launch_app("notepad")
    assert popen.calls == [(["notepad.exe"], {})]
    assert result.success and result.display_name == "Notepad"


def test_calculator_windows_argv():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    tasks.launch_app("calculator")
    assert popen.calls[0][0] == ["calc.exe"]


def test_file_explorer_windows_argv():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    tasks.launch_app("file explorer")
    assert popen.calls[0][0] == ["explorer.exe"]


def test_paint_windows_argv():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    tasks.launch_app("paint")
    assert popen.calls[0][0] == ["mspaint.exe"]


def test_notepad_linux_fallback():
    popen = FakePopen()
    tasks = make_tasks("Linux", popen=popen)
    tasks.launch_app("notepad")
    assert popen.calls[0][0] == ["gedit"]


def test_calculator_macos_fallback():
    popen = FakePopen()
    tasks = make_tasks("Darwin", popen=popen)
    tasks.launch_app("calculator")
    assert popen.calls[0][0] == ["open", "-a", "Calculator"]


def test_no_shell_is_ever_used():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    for app in ("notepad", "calculator", "file explorer", "paint"):
        tasks.launch_app(app)
    for argv, kwargs in popen.calls:
        assert isinstance(argv, list)
        assert not kwargs.get("shell"), "shell=True is forbidden"
        assert kwargs.get("shell") is not True


def test_browser_special_case_uses_webbrowser_module():
    browser = FakeBrowser()
    tasks = make_tasks("Windows", browser=browser)
    result = tasks.launch_app("browser")
    assert result.success
    assert browser.urls == [Config.BROWSER_HOME_URL]


def test_confirmation_declined_blocks_launch():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    result = tasks.launch_app("command prompt", confirm_callback=lambda d: False)
    assert not result.success
    assert "Cancelled" in result.message
    assert popen.calls == []


def test_confirmation_missing_blocks_launch():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    result = tasks.launch_app("command prompt")  # no callback provided
    assert not result.success
    assert popen.calls == []


def test_confirmation_accepted_launches():
    popen = FakePopen()
    tasks = make_tasks("Windows", popen=popen)
    result = tasks.launch_app("command prompt", confirm_callback=lambda d: True)
    assert result.success
    assert popen.calls[0][0] == ["cmd.exe"]


def test_missing_executable_raises_launch_error():
    popen = FakePopen(error=FileNotFoundError("notepad.exe"))
    tasks = make_tasks("Windows", popen=popen)
    with pytest.raises(AppLaunchError):
        tasks.launch_app("notepad")


def test_os_error_raises_launch_error():
    popen = FakePopen(error=OSError("access denied"))
    tasks = make_tasks("Windows", popen=popen)
    with pytest.raises(AppLaunchError):
        tasks.launch_app("notepad")


def test_supported_apps_listing():
    tasks = make_tasks()
    apps = tasks.get_supported_apps()
    assert "Notepad" in apps and "Calculator" in apps and "File Explorer" in apps


def test_supported_websites_listing():
    tasks = make_tasks()
    sites = tasks.get_supported_websites()
    assert "youtube" in sites and "github" in sites


def test_open_website_success():
    browser = FakeBrowser()
    tasks = make_tasks("Windows", browser=browser)
    result = tasks.open_website("youtube")
    assert result.success
    assert browser.urls == ["https://www.youtube.com/"]


def test_open_website_unknown_is_rejected():
    browser = FakeBrowser()
    tasks = make_tasks("Windows", browser=browser)
    with pytest.raises(UnsupportedAppError):
        tasks.open_website("definitely-not-a-site")


def test_open_website_browser_failure():
    tasks = make_tasks("Windows", browser=FakeBrowser(opened=False))
    with pytest.raises(AppLaunchError):
        tasks.open_website("youtube")


def test_launch_result_dataclass():
    result = LaunchResult(True, "ok", "Notepad")
    assert result.success and result.message == "ok" and result.display_name == "Notepad"
