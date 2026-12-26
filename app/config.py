import os

DATABASE_URL = os.environ["DATABASE_URL"]
JWT_SECRET = os.environ["JWT_SECRET"]
EVAL_HOOKS = os.getenv("EVAL_HOOKS", "false").lower() == "true"
