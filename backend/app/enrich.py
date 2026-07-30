"""Email audit (domain-match + name-match), free-mail exclusion, website derivation, Sendable.

Ported from n8n Sub-C "Email Audit (Domain + Name)". Only emails that pass the audit are sent to
MillionVerifier. `Sendable = MV result == 'ok' AND Domain Match == 'yes'` (both gates required —
the domain gate stops a person's personal/other-employer email shipping as clean).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# ~60 free / generic mail domains — an email on any of these is NOT a corporate match.
FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "yahoo.co.in", "yahoo.fr",
    "yahoo.de", "yahoo.es", "yahoo.it", "ymail.com", "rocketmail.com",
    "hotmail.com", "hotmail.co.uk", "hotmail.fr", "hotmail.de", "hotmail.it", "hotmail.es",
    "outlook.com", "outlook.fr", "outlook.de", "live.com", "live.co.uk", "live.nl",
    "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "protonmail.com", "proton.me",
    "pm.me", "gmx.com", "gmx.de", "gmx.net", "web.de", "t-online.de", "freenet.de",
    "mail.com", "zoho.com", "yandex.com", "yandex.ru", "mail.ru",
    "ziggo.nl", "kpnmail.nl", "planet.nl", "home.nl", "hetnet.nl", "xs4all.nl",
    "telenet.be", "skynet.be", "wanadoo.fr", "orange.fr", "free.fr", "sfr.fr", "laposte.net",
    "libero.it", "tin.it", "virgilio.it", "terra.com", "bol.com.br", "uol.com.br",
    "qq.com", "163.com", "126.com", "naver.com",
}

# Domains that are NEVER a real company website: URL shorteners, link-in-bio pages, and social
# platforms. A lead whose "website" is one of these has no real domain to source/verify an email
# against — and synthesizing e.g. chris@linkedin.com produces a mailbox MillionVerifier confirms as
# "ok" but that obviously isn't the person's work email (Brent's deep-dive). Extendable list.
NON_COMPANY_DOMAINS = {
    # --- URL shorteners (Brent's list + expanded) ---
    "bit.ly", "bitly.com", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "buff.ly", "is.gd", "rebrand.ly",
    "rb.gy", "cutt.ly", "shorturl.at", "s.id", "tiny.cc", "v.gd", "x.co", "soo.gd", "lnk.to", "po.st",
    "qr.ae", "adf.ly", "bl.ink", "short.io", "tly.so", "tr.im", "clck.ru", "shrtco.de", "tiny.pl",
    "t.ly", "j.mp", "mcaf.ee", "amzn.to", "youtu.be", "wp.me", "ift.tt", "dlvr.it", "trib.al", "spr.ly",
    "ln.is", "hub.am", "snip.ly", "ctt.ec", "fw.to", "kutt.it", "1url.com", "u.to", "cli.re",
    "smarturl.it", "hyperurl.co", "urlz.fr", "urlgeni.us", "shorte.st", "linkbucks.com", "git.io",
    "g.co", "apple.co", "spoti.fi", "flip.it", "nyti.ms", "redd.it", "sh.st", "tgr.ph", "db.tt",
    "dld.bz", "ity.im", "gg.gg", "shrturi.com", "shorturl.gg", "lnkd.in", "fb.me", "chilp.it",
    "clkuk.com", "prettyli.nk", "onelink.to", "l8r.it", "qrco.de", "flowco.de", "vist.ly", "ur.ly",
    # --- link-in-bio / bio pages ---
    "linktr.ee", "linkin.bio", "beacons.ai", "campsite.bio", "lnk.bio", "milkshake.app", "shor.by",
    "taplink.cc", "solo.to", "bio.link", "carrd.co", "tap.bio", "znk.io", "koji.to", "flowcode.com",
    "withkoji.com", "bio.site", "allmylinks.com", "linkpop.com", "stan.store", "hoo.be", "msha.ke",
    "komi.io", "snipfeed.co", "direct.me", "contactinbio.com", "biolinky.co", "heylink.me", "about.me",
    "linkfly.to", "willow.co", "znap.link", "biolink.us", "lynk.id", "many.link", "ee.link",
    "link.me", "url.bio", "mez.link", "linkbio.co", "feedlink.io", "lnk.bio", "shorby.com",
    "later.com", "linkstack.org", "gravatar.com", "linktree.com", "bio.fm",
    # --- social / media / profile platforms ---
    "linkedin.com", "facebook.com", "fb.com", "instagram.com", "twitter.com", "x.com", "youtube.com",
    "tiktok.com", "pinterest.com", "threads.net", "m.me", "wa.me", "snapchat.com", "reddit.com",
    "tumblr.com", "discord.gg", "discord.com", "t.me", "telegram.me", "telegram.org", "whatsapp.com",
    "wa.link", "twitch.tv", "vimeo.com", "dailymotion.com", "flickr.com", "behance.net", "dribbble.com",
    "patreon.com", "onlyfans.com", "cash.app", "venmo.com", "paypal.me", "gofundme.com",
    "kickstarter.com", "eventbrite.com", "meetup.com", "quora.com", "medium.com", "substack.com",
    "mastodon.social", "bsky.app", "vk.com", "weibo.com", "line.me", "kakao.com", "clubhouse.com",
    "tumblr.co", "youtube.be", "fb.watch",
}


def is_non_company_domain(domain_or_url: str) -> bool:
    """True if a domain/URL is a shortener, link-in-bio, or social platform (not a real company site).
    Matches subdomains too (m.linkedin.com, careers.linktr.ee) via the registrable last-two labels."""
    d = normalize_domain(domain_or_url)
    if not d:
        return False
    if d in NON_COMPANY_DOMAINS:
        return True
    parts = d.split(".")
    return len(parts) >= 2 and ".".join(parts[-2:]) in NON_COMPANY_DOMAINS


_CC_SLD = {"co.uk", "com.au", "co.nz", "co.za", "com.br", "co.in", "co.jp", "com.mx", "com.sg"}
_ENT_SUFFIX = re.compile(
    r"\b(gmbh|bv|b\.v\.|nv|n\.v\.|llc|ltd|limited|inc|corp|corporation|co|company|ag|sa|s\.a\.|"
    r"srl|spa|plc|group|holding|holdings|international|global)\b")


def _ascii(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def normalize_domain(value: str) -> str:
    v = _ascii(value).strip()
    v = re.sub(r"^https?://", "", v)
    v = re.sub(r"^www\.", "", v)
    v = v.split("/")[0].split("?")[0].strip()
    return v


def root_label(domain: str) -> str:
    """The registrable label: 'foo.co.uk' -> 'foo', 'foo.com' -> 'foo'."""
    d = normalize_domain(domain)
    if not d or "." not in d:
        return d
    parts = d.split(".")
    last2 = ".".join(parts[-2:])
    if last2 in _CC_SLD and len(parts) >= 3:
        return parts[-3]
    return parts[-2]


def company_slug(name: str) -> str:
    s = _ascii(name)
    s = _ENT_SUFFIX.sub(" ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def is_free_mail(email: str) -> bool:
    dom = (email.split("@", 1)[1].lower() if "@" in email else "")
    return dom in FREE_MAIL


def domain_match(email: str, company_name: str = "", website: str = "") -> str:
    """'yes' if the email domain matches the company website root or company-name slug; else 'no'.
    Free-mail always 'no'."""
    if "@" not in (email or ""):
        return "no"
    if is_free_mail(email):
        return "no"
    email_dom = email.split("@", 1)[1]
    if is_non_company_domain(email_dom):     # e.g. chris@linkedin.com is never a real company match
        return "no"
    email_root = root_label(email_dom)
    if not email_root:
        return "no"
    # A junk "website" (linkedin.com, linktr.ee…) can't corroborate a match — ignore it, so a
    # linkedin.com email doesn't "match" a linkedin.com website and sneak through as sendable.
    web_root = root_label(website) if (website and not is_non_company_domain(website)) else ""
    if web_root and (web_root == email_root or web_root in email_root or email_root in web_root):
        return "yes"
    slug = company_slug(company_name)
    if slug and (slug == email_root or slug in email_root or email_root in slug):
        return "yes"
    return "no"


def name_match(email: str, first_name: str = "", last_name: str = "") -> str:
    if "@" not in (email or ""):
        return "no"
    prefix = re.sub(r"[^a-z0-9]", "", _ascii(email.split("@", 1)[0]))
    f = re.sub(r"[^a-z0-9]", "", _ascii(first_name))
    l = re.sub(r"[^a-z0-9]", "", _ascii(last_name))
    checks: list[bool] = []
    if f and len(f) >= 2:
        checks.append(f in prefix)
    if l and len(l) >= 2:
        checks.append(l in prefix)
    if f and l:
        fi, li = f[0], l[0]
        checks += [
            prefix == fi + l, prefix == f + li, prefix == f + l, prefix == l + f,
            prefix == l + fi, prefix == li + f,
        ]
    return "yes" if any(checks) else "no"


def should_verify(email: str, company_name: str = "", website: str = "",
                  first_name: str = "", last_name: str = "") -> bool:
    """Gate before spending a MillionVerifier credit: domain AND name must plausibly match."""
    return (domain_match(email, company_name, website) == "yes"
            and name_match(email, first_name, last_name) == "yes")


def sendable(mv_result: str, dmatch: str) -> bool:
    return (mv_result or "").lower() == "ok" and dmatch == "yes"


def pattern_candidates(first_name: str, last_name: str, domain: str) -> list[str]:
    """Standard email-format guesses for a lead on a known corporate domain (ported from the n8n
    email-recovery waterfall): first.last, first, flast, f.last, firstlast, last.first @ domain.
    Skips free-mail / invalid domains. Order = confidence (best first)."""
    dom = normalize_domain(domain)
    if not dom or "." not in dom or dom in FREE_MAIL or is_non_company_domain(dom):
        return []   # junk "website" (linkedin.com, linktr.ee, bit.ly…) -> no real domain to guess on
    f = re.sub(r"[^a-z0-9]", "", _ascii(first_name))
    l = re.sub(r"[^a-z0-9]", "", _ascii(last_name))
    if not f or not l:
        # No surname -> we can't build a PERSON-SPECIFIC address. A bare `first@domain` (e.g.
        # ebba@acme.com) collides for any two people sharing a first name at the same company —
        # MillionVerifier confirms the mailbox is real but not WHO owns it. Never guess those.
        return []
    locals_ = [f"{f}.{l}", f"{f[0]}{l}", f"{f[0]}.{l}", f"{f}{l}", f"{l}.{f}"]
    seen, out = set(), []
    for lp in locals_:
        e = f"{lp}@{dom}"
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


def derive_website(company_website: str = "", email: str = "", company_name: str = "") -> str:
    """3-tier: real company website -> non-free email domain -> synthesized slug.com."""
    if company_website:
        return normalize_domain(company_website)
    if email and "@" in email and not is_free_mail(email):
        dom = normalize_domain(email.split("@", 1)[1])
        if "." in dom:
            return dom
    slug = company_slug(company_name)
    return f"{slug}.com" if slug else ""
