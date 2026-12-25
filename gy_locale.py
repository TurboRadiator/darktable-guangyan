"""Choose an installed UTF-8 locale before importing GTK or native workers."""

import locale
import os
import re


def _candidates(env):
    # darktable exports its UI choice as LANGUAGE. It can contain a gettext
    # fallback list, and older Lua panels may have forced LC_ALL=C.UTF-8.
    preferences = env.get("LANGUAGE", "").split(":")
    preferences.extend(env.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LC_CTYPE", "LANG"))
    for pref in preferences:
        # A bare zh_CN or en_US can resolve to GB2312 or ISO-8859-1.
        # Preserve the requested territory, then try the language default.
        base = re.split(r"[.@]", pref, maxsplit=1)[0].replace("-", "_")
        if not re.fullmatch(r"[a-zA-Z]{2,3}(_[a-zA-Z]{2})?", base):
            continue
        lang, _, region = base.lower().partition("_")
        if region:
            yield f"{lang}_{region.upper()}.UTF-8"
        default = locale.normalize(lang).split(".")[0]
        yield default + ".UTF-8"
        yield lang + ".UTF-8"
    yield "C.UTF-8"
    yield "en_US.UTF-8"
    yield "UTF-8"


def configure_locale():
    """Run once in the isolated worker, before GTK starts any threads."""
    if os.name == "nt":
        # MSVCRT has no nl_langinfo. Try the universal CRT UTF-8 code page.
        try:
            return locale.setlocale(locale.LC_CTYPE, ".UTF8")
        except locale.Error:
            return locale.setlocale(locale.LC_CTYPE, "")
    for candidate in dict.fromkeys(_candidates(os.environ)):
        try:
            locale.setlocale(locale.LC_ALL, candidate)
        except locale.Error:
            continue
        if locale.nl_langinfo(locale.CODESET).lower().replace("-", "") == "utf8":
            # GTK calls setlocale again during initialization. Keep gettext's
            # LANGUAGE list intact and never modify darktable's own environment.
            os.environ["LC_ALL"] = candidate
            return candidate
    raise RuntimeError("当前运行环境没有可用的 UTF-8 区域设置")
