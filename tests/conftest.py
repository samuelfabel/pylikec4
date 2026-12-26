from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TUTORIAL_C4 = (ROOT / "examples" / "tutorial" / "tutorial.c4").read_text(encoding="utf-8")
SAAS_C4 = (ROOT / "examples" / "saas" / "model.c4").read_text(encoding="utf-8")

SIMPLE_C4 = """
specification {
  element actor
  element system
  element component
  element database
  tag deprecated
  tag v1
}

model {
  user = actor 'User'
  cloud = system 'Cloud' {
    api = component 'API'
    web = component 'Web'
    db = database 'DB'
    web -> api 'calls'
    api -> db 'queries'
  }
  other = system 'Other' {
    api = component 'Other API'
  }
  user -> web 'opens'
}
"""
