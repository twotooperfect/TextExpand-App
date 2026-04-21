"""
snippet_manager.py — Snippet storage and lookup.

Snippets are stored as JSON in ~/.textexpand/snippets.json.
On first run, a set of default snippets is written to disk.
"""

import json
from pathlib import Path
from typing import Dict, Optional, Tuple


DEFAULT_SNIPPETS: Dict[str, dict] = {

    ";offer": {
        "description": "Offer Letter Opener",
        "expansion": (
            "Dear {{Candidate Name}},\n\n"
            "We are delighted to extend an offer of employment for the "
            "{{menu:Role Type|Full-Time|Part-Time|Contract}} position of "
            "{{Job Title}} at {{Company Name}}.\n\n"
            "Your anticipated start date is {{datepick:Start Date}}, "
            "with an annual {{menu:Comp Type|salary|hourly rate}} of ${{Compensation}}.\n\n"
            "{{opt:Include Signing Bonus|You will also receive a one-time signing bonus of ${{Signing Bonus Amount}}, "
            "payable within 30 days of your start date.}}\n\n"
            "{{opt:Include Relocation|A relocation assistance package of ${{Relocation Amount}} "
            "will be provided to support your transition.}}\n\n"
            "Please review the attached formal offer letter and return a signed copy by "
            "{{datepick:Response Deadline}}.\n\n"
            "{{menu:Closing|Warm regards|Best regards|Sincerely}},\n"
            "{{Your Name}}\n"
            "Talent Acquisition"
        ),
    },

    ";reject": {
        "description": "Candidate Rejection",
        "expansion": (
            "Dear {{Candidate Name}},\n\n"
            "Thank you for your interest in the {{Job Title}} position "
            "and for taking the time to speak with our team.\n\n"
            "After careful consideration, we have decided to move forward "
            "with another candidate whose background more closely aligns "
            "with our current needs.\n\n"
            "{{opt:Include Feedback|We particularly appreciated {{ml:Positive Observation}}. "
            "We encourage you to apply for future openings that match your experience.}}\n\n"
            "We wish you the very best in your job search and future endeavors.\n\n"
            "{{menu:Closing|Warm regards|Best regards|Sincerely}},\n"
            "{{Your Name}}\n"
            "Talent Acquisition"
        ),
    },

    ";screen": {
        "description": "Phone Screen Request",
        "expansion": (
            "Hi {{Candidate Name}},\n\n"
            "Thank you for applying for the {{Job Title}} role — "
            "your background looks like a strong fit and we'd love to connect.\n\n"
            "Are you available for a {{menu:Duration|30-minute|45-minute|1-hour}} "
            "phone screen on {{datepick:Proposed Date}} at "
            "{{menu:Proposed Time|9:00 AM|10:00 AM|11:00 AM|1:00 PM|2:00 PM|3:00 PM|4:00 PM}} "
            "{{menu:Timezone|ET|CT|MT|PT}}?\n\n"
            "The call will be with {{Interviewer Name}}, {{Interviewer Title}}.\n\n"
            "{{opt:Include Dial-In|You will receive a calendar invite with a dial-in number. "
            "If you prefer a video call instead, just let us know.}}\n\n"
            "Please reply to confirm or suggest an alternative time that works for you.\n\n"
            "{{menu:Closing|Best regards|Warm regards|Thanks}},\n"
            "{{Your Name}}\n"
            "Talent Acquisition"
        ),
    },

    ";interview": {
        "description": "Interview Confirmation",
        "expansion": (
            "Dear {{Candidate Name}},\n\n"
            "We are pleased to confirm your interview for the {{Job Title}} position "
            "on {{datepick:Interview Date}} at {{Interview Time}} "
            "{{menu:Timezone|ET|CT|MT|PT}}.\n\n"
            "Format: {{menu:Interview Format|Video (Zoom)|Video (Teams)|In-Person|Phone}}\n\n"
            "{{opt:In-Person Details|Please plan to arrive at {{Office Address}} and ask "
            "for {{Reception Contact}} at the front desk. We recommend arriving 10 minutes early.}}\n\n"
            "You will be meeting with:\n"
            "{{ml:Interview Panel}}\n\n"
            "{{opt:Include Prep Note|To help you prepare, we suggest reviewing:\n"
            "{{ml:Prep Topics}}}}\n\n"
            "Please don't hesitate to reach out if you need to reschedule or have any questions.\n\n"
            "{{menu:Closing|Best regards|Warm regards|Sincerely}},\n"
            "{{Your Name}}\n"
            "Talent Acquisition"
        ),
    },

    ";followup": {
        "description": "Post-Interview Follow-Up",
        "expansion": (
            "Dear {{Candidate Name}},\n\n"
            "Thank you for taking the time to interview for the {{Job Title}} position "
            "on {{datepick:Interview Date}}. We truly enjoyed learning about your "
            "experience and background.\n\n"
            "{{menu:Status Update|"
            "We are currently completing our interview process and will be in touch soon.|"
            "We are excited to move you forward to the next stage of our process.|"
            "We are conducting reference checks and will follow up within the week.|"
            "We are finalizing our decision and expect to have an update by end of week.}}\n\n"
            "{{opt:Include Next Steps|Your next step will be {{ml:Next Steps Description}}, "
            "tentatively scheduled for {{datepick:Next Step Date}}.}}\n\n"
            "Please don't hesitate to reach out if you have any questions in the meantime.\n\n"
            "{{menu:Closing|Warm regards|Best regards|Sincerely}},\n"
            "{{Your Name}}\n"
            "Talent Acquisition"
        ),
    },

    ";today": {
        "description": "Today's date",
        "expansion": "{{date}}",
    },

    ";sig": {
        "description": "Email signature",
        "expansion": "Best regards,\n{{Your Name}}\n{{menu:Title|Talent Acquisition Coordinator|Talent Acquisition Specialist|Recruiter|HR Business Partner}}",
    },

}


class SnippetManager:
    """Manages snippets: load, save, CRUD, and abbreviation matching."""

    def __init__(self) -> None:
        self.data_dir = Path.home() / ".textexpand"
        self.snippets_file = self.data_dir / "snippets.json"
        self.snippets: Dict[str, dict] = {}
        self._load()

    # ------------------------------------------------------------------ #
    # Persistence                                                          #
    # ------------------------------------------------------------------ #

    def _load(self) -> None:
        """Load from disk; write defaults on first run."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if self.snippets_file.exists():
                with open(self.snippets_file, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                self.snippets = data.get("snippets", {})
            else:
                self.snippets = {k: dict(v) for k, v in DEFAULT_SNIPPETS.items()}
                self._save()
        except Exception as exc:
            print(f"[TextExpand] Warning: could not load snippets — {exc}")
            self.snippets = {k: dict(v) for k, v in DEFAULT_SNIPPETS.items()}

    def _save(self) -> None:
        """Persist snippets to disk (atomic write via temp file)."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.snippets_file.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"snippets": self.snippets}, fh, indent=2, ensure_ascii=False)
            tmp.replace(self.snippets_file)
        except Exception as exc:
            print(f"[TextExpand] Warning: could not save snippets — {exc}")

    # ------------------------------------------------------------------ #
    # CRUD                                                                 #
    # ------------------------------------------------------------------ #

    def add_or_update(self, abbreviation: str, expansion: str, description: str = "") -> bool:
        """Add or update a snippet.  Returns True on success."""
        if not abbreviation or not expansion:
            return False
        self.snippets[abbreviation] = {
            "expansion": expansion,
            "description": description,
        }
        self._save()
        return True

    def delete(self, abbreviation: str) -> bool:
        """Delete a snippet by abbreviation.  Returns True if it existed."""
        if abbreviation in self.snippets:
            del self.snippets[abbreviation]
            self._save()
            return True
        return False

    def get(self, abbreviation: str) -> Optional[dict]:
        """Return snippet dict or None."""
        return self.snippets.get(abbreviation)

    def get_all(self) -> Dict[str, dict]:
        """Return a shallow copy of all snippets."""
        return dict(self.snippets)

    # ------------------------------------------------------------------ #
    # Matching                                                             #
    # ------------------------------------------------------------------ #

    def match(self, buffer: str) -> Optional[Tuple[str, str]]:
        """
        Return (abbreviation, expansion) if the buffer ends with a known
        abbreviation preceded by a word boundary (or start of buffer).
        Longest match wins.  Returns None if no match.
        """
        for abbr in sorted(self.snippets, key=len, reverse=True):
            if not buffer.endswith(abbr):
                continue
            # Ensure the character before the abbreviation is not alphanumeric
            # so we don't trigger inside a word (e.g. "desig" matching ";sig").
            idx = len(buffer) - len(abbr)
            if idx > 0 and buffer[idx - 1].isalnum():
                continue
            return abbr, self.snippets[abbr]["expansion"]
        return None
