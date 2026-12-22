"""Fresh wordings for the Annex VIII rule, expected answer fixed before the first run (20 December).

    python annex_wordings.py        prints every wording the rule reads differently from the label

Written after the rule, without changing it afterwards: this is the rule's error rate on wordings it
was not built on. True = the answer is the list in Annex VIII.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["REGENOLD_SKIP_DOTENV"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from app.engines.annex_content import asks_for_annex_content  # noqa: E402

WORDINGS = [
    ("Which data must we enter in the EU database before placing our high-risk AI system on the market?", True),
    ("What exactly do we need to fill in when registering under Article 49?", True),
    ("Can you tell me what details the EU database requires from a provider?", True),
    ("Our hospital is a public deployer. What must we submit to register our use of the AI system?", True),
    ("What has to be uploaded to the EU database for an Annex III system?", True),
    ("Please list all information needed for registration of a high-risk AI system.", True),
    ("What are the fields of Annex VIII Section C?", True),
    ("What does a registration in the EU database consist of?", True),
    ("If we conclude our Annex III system is not high-risk, what information do we still have to register?", True),
    ("How detailed is the entry for a high-risk AI system in the EU database, and what does it contain?", True),
    ("What is the purpose of the EU database?", False),
    ("Who can see the information in the EU database?", False),
    ("Is registration in the EU database required for limited-risk systems?", False),
    ("What is the deadline to register a high-risk AI system?", False),
    ("What penalties apply for supplying incorrect information when registering?", False),
    ("Which systems must be registered in the non-public section of the EU database?", False),
    ("What information must the instructions for use contain, and where is the system registered?", False),
    ("Must the EU declaration of conformity be registered, and what does it contain?", False),
    ("What logs must be kept and does the deployer have to register?", False),
    ("What information does a notified body enter in its register of certificates?", False),
]


def main() -> None:
    wrong = [(q, want) for q, want in WORDINGS if asks_for_annex_content(q, "Annex VIII") is not want]
    for label in (True, False):
        n = sum(want is label for _, want in WORDINGS)
        print(f"expected {label}: {n - sum(want is label for _, want in wrong)} of {n} read right")
    for q, want in wrong:
        print(f"  expected {want}: {q}")


if __name__ == "__main__":
    main()
