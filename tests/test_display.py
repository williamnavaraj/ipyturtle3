import asyncio
import base64
import unittest
from unittest.mock import patch

from IPython.core.interactiveshell import InteractiveShell

from ipyturtle3 import Canvas


def png(name):
    return b"\x89PNG\r\n\x1a\n" + name


class FakeFrontend:
    """Answers each sync_image_data toggle to True with the current canvas."""

    def __init__(self, canvas, final, unstable=0):
        self.final = final
        self.unstable = unstable
        self.snapshots = 0
        self.canvas = canvas
        canvas.observe(self.on_toggle, names="sync_image_data")

    def on_toggle(self, change):
        if change["new"]:
            self.snapshots += 1
            frame = self.final
            if self.snapshots <= self.unstable:
                frame = png(b"partial%d" % self.snapshots)
            asyncio.get_running_loop().call_later(
                0.01, self.canvas.set_trait, "image_data", frame
            )


class DisplaySnapshotTests(unittest.TestCase):
    def run_scenario(self, settle, late_stale_frame, unstable=0):
        shell = InteractiveShell.instance()

        async def main():
            canvas = Canvas()
            with patch.object(shell.display_pub, "publish") as publish:
                stop = canvas.display(settle=settle)
                frontend = FakeFrontend(canvas, png(b"final"), unstable)
                publish.reset_mock()
                for n in range(5):
                    canvas.set_trait("image_data", png(b"burst%d" % n))
                    await asyncio.sleep(0.005)
                await asyncio.sleep(settle + 0.2)
                if late_stale_frame:
                    canvas.set_trait("image_data", png(b"stale"))
                    await asyncio.sleep(settle + 0.2)
                stop()
                datas = [c.kwargs["data"] for c in publish.call_args_list]
                for d in datas:
                    self.assertIn("application/vnd.jupyter.widget-view+json", d)
                frames = [base64.b64decode(d["image/png"]) for d in datas]
                return frames, frontend.snapshots

        return asyncio.run(main())

    def test_burst_publishes_only_the_snapshot(self):
        frames, snapshots = self.run_scenario(0.05, late_stale_frame=False)
        self.assertEqual(frames, [png(b"final")])
        self.assertEqual(snapshots, 2)

    def test_changing_snapshots_are_retried_until_stable(self):
        frames, snapshots = self.run_scenario(0.05, False, unstable=2)
        self.assertEqual(frames, [png(b"final")])
        self.assertEqual(snapshots, 4)

    def test_late_stale_frame_is_replaced_by_a_new_snapshot(self):
        frames, snapshots = self.run_scenario(0.05, late_stale_frame=True)
        self.assertEqual(frames[-1], png(b"final"))
        self.assertNotIn(png(b"stale"), frames)
        self.assertEqual(snapshots, 4)

    def test_snapshot_fires_even_when_image_is_unchanged(self):
        canvas = Canvas()
        seen = []
        canvas.observe(lambda c: seen.append(c["new"]), names="image_data")
        canvas.set_trait("image_data", png(b"same"))
        canvas.snapshot()
        canvas.set_trait("image_data", png(b"same"))
        self.assertEqual(seen, [png(b"same"), None, png(b"same")])


if __name__ == "__main__":
    unittest.main()
