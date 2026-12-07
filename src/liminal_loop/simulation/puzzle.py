"""Hangman Terminal state for a single cycle. Only public() goes into a sighting."""

LETTERS = ("A", "D", "G", "I", "N", "V")
SLOTS = 14
MISTAKE_LIMIT = 6
_TITLE = "IN-A-GADDA-DA-VIDA"
_SOLUTION = _TITLE.replace("-", "")
RULES = ("Restore the missing song title. Choose a slot from 0 to 13, left to right, skipping the fixed hyphens. "
         "Either enter one of the six uppercase letters into a slot or guess the full title. "
         "Letters can be reused. Correct slots lock. Six distinct wrong letter-slot pairs or wrong words "
         "reset the office. Repeats cost nothing. "
         "Complete the display to release both exit locks.")


class Puzzle:
    def __init__(self, config):
        self.config = config
        self.signals = set()
        self.correct = {}
        self.wrong = set()
        self.wrong_words = set()

    @property
    def status(self):
        if len(self.correct) == SLOTS:
            return "solved"
        if len(self.wrong) + len(self.wrong_words) == MISTAKE_LIMIT:
            return "failed"
        return "active"

    def public(self):
        slots = iter(self.correct.get(i, "_") for i in range(SLOTS))
        return dict(pattern="".join("-" if c == "-" else next(slots) for c in _TITLE),
                    letters=list(LETTERS), mistakes_remaining=MISTAKE_LIMIT-len(self.wrong)-len(self.wrong_words),
                    correct=dict(self.correct), status=self.status, rules=RULES)

    def place(self, data):
        if not isinstance(data, dict):
            return "invalid", "Choose one slot and one letter."
        if data.keys() == {"word"}:
            word = data["word"]
            if not isinstance(word, str) or not word.strip() or len(word) > 80:
                return "invalid", "Enter a non-empty word of at most 80 characters."
            normalized = "".join(char for char in word.upper() if char.isalpha())
            if not normalized:
                return "invalid", "Enter a word using letters."
            if self.status != "active":
                return "filled", "The terminal is no longer active."
            if normalized == _SOLUTION:
                self.correct = dict(enumerate(_SOLUTION))
                return "correct", "The word is correct."
            if normalized in self.wrong_words:
                return "repeat", "That word already failed in this cycle."
            self.wrong_words.add(normalized)
            return "incorrect", "That word is not correct."
        if data.keys() != {"slot", "letter"}:
            return "invalid", "Choose one slot and one letter, or guess the full word."
        slot, letter = data["slot"], data["letter"]
        if type(slot) is not int or not 0 <= slot < SLOTS or letter not in LETTERS:
            return "invalid", "Use slot 0–13 and one uppercase keyboard letter."
        if slot in self.correct or self.status != "active":
            return "filled", "That slot is locked."
        if (slot, letter) in self.wrong:
            return "repeat", "That pair already failed in this cycle."
        if _SOLUTION[slot] == letter:
            self.correct[slot] = letter
            return "correct", f"Slot {slot} accepted {letter}."
        self.wrong.add((slot, letter))
        return "incorrect", f"Slot {slot} rejected {letter}."

    def on_action(self, agent, action, result):
        """The existing puzzle hook can still be overridden by a custom experiment."""
        if result.ok and action.get("action") in {"inspect", "interact"}:
            self.signals.add((agent, action["action"], action["object_id"]))
        if result.observation.get("outcome") == "correct" and self.status == "solved":
            return "unlock"
        if result.observation.get("outcome") == "incorrect" and self.status == "failed":
            return "reset"
        return None
