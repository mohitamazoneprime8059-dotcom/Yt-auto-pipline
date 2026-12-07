import os, sys, time

print("DAILY_LOOP STARTING", flush=True)
print("STEP 1: Python & env check", sys.version.split()[0], flush=True)
print("STEP 2: Secrets check -> YT_TOKEN_B64:", bool(os.environ.get("YT_TOKEN_B64")), "GEMINI_API_KEY:", bool(os.environ.get("GEMINI_API_KEY")), flush=True)
time.sleep(1)
print("STEP 3: Test loop running...", flush=True)
print("DONE: Test script completed cleanly", flush=True)
