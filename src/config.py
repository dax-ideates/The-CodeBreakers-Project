import os


def hosted():
    return os.getenv("CLEARCLAUSE_HOSTED") == "1" or os.getenv("VERCEL_ENV") in {
        "preview", "production"
    }
