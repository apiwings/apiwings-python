"""Publish a post with an image to Bluesky and LinkedIn.

APIWINGS_API_KEY=aw_test_... python examples/publish.py PROFILE_ID ./photo.jpg
"""
import sys
import time

from apiwings import ApiWings

profile_id, image = sys.argv[1], sys.argv[2]
aw = ApiWings()  # key from APIWINGS_API_KEY

media_id = aw.upload_media(image)
post = aw.create_post(profile_id, "Hello from Python", [{"platform": "bluesky"}, {"platform": "linkedin"}], media=[media_id])

while post["status"] in ("queued", "scheduled"):
    time.sleep(2)
    post = aw.get_post(post["id"])
for t in post["platforms"]:
    print(t["platform"], t["status"], t.get("url"), t.get("visibility"), t.get("error"))
