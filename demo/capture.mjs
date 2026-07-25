/**
 * Renders the demo media: a scripted terminal, and the real viewer driven live.
 * Requires a running `codegraph view --serve --port 7777` for the viewer clip.
 */
import { chromium } from "playwright-core";
import { execFileSync } from "node:child_process";
import { mkdirSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { homedir } from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const FRAMES = join(HERE, ".frames");
const CHROME = process.env.CHROME_PATH ||
  join(homedir(), "AppData/Local/ms-playwright/chromium-1208/chrome-win64/chrome.exe");
const FPS = 12;

function ffmpeg(args) {
  execFileSync("ffmpeg", ["-y", ...args], { stdio: "ignore" });
}

function encode(name, width) {
  const src = join(FRAMES, "f%04d.png");
  const gif = join(HERE, `${name}.gif`);
  const palette = join(FRAMES, "palette.png");
  const filters = `fps=${FPS},scale=${width}:-1:flags=lanczos`;
  ffmpeg(["-i", src, "-vf", `${filters},palettegen=max_colors=160`, palette]);
  ffmpeg(["-framerate", String(FPS), "-i", src, "-i", palette,
    "-lavfi", `${filters} [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=3`, "-loop", "0", gif]);
  ffmpeg(["-framerate", String(FPS), "-i", src, "-c:v", "libx264", "-preset", "slow", "-crf", "20",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart", join(HERE, `${name}.mp4`)]);
  return gif;
}

async function captureTerminal(browser) {
  rmSync(FRAMES, { recursive: true, force: true });
  mkdirSync(FRAMES, { recursive: true });
  const page = await browser.newPage({ viewport: { width: 1000, height: 600 }, deviceScaleFactor: 2 });
  await page.goto("file:///" + join(HERE, "terminal.html").replace(/\\/g, "/"));
  const end = 13600, step = 1000 / FPS;
  let i = 0;
  for (let t = 0; t <= end; t += step) {
    await page.evaluate((ms) => window.renderAt(ms), t);
    await page.screenshot({ path: join(FRAMES, `f${String(i++).padStart(4, "0")}.png`) });
  }
  for (let h = 0; h < FPS * 1.5; h++) {
    await page.screenshot({ path: join(FRAMES, `f${String(i++).padStart(4, "0")}.png`) });
  }
  await page.close();
  console.log("terminal:", encode("terminal", 1000), `${i} frames`);
}

async function captureViewer(browser) {
  rmSync(FRAMES, { recursive: true, force: true });
  mkdirSync(FRAMES, { recursive: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.goto("http://127.0.0.1:7777/");
  await page.waitForTimeout(4000);

  let i = 0;
  const shoot = async (n = 1) => {
    for (let k = 0; k < n; k++) {
      await page.screenshot({ path: join(FRAMES, `f${String(i++).padStart(4, "0")}.png`) });
      await page.waitForTimeout(1000 / FPS);
    }
  };

  await shoot(14);
  for (const view of ["tree", "flow", "layers", "treemap", "matrix"]) {
    await page.click(`.tab[data-v="${view}"]`);
    await shoot(view === "tree" ? 16 : 14);
  }
  await page.click('.tab[data-v="folder"]');
  await shoot(10);
  await page.keyboard.press("`");
  await shoot(4);
  await page.fill("#cmd", "advise");
  await shoot(3);
  await page.keyboard.press("Enter");
  await shoot(22);
  await page.close();
  console.log("viewer:", encode("viewer", 1280), `${i} frames`);
}

const browser = await chromium.launch({ executablePath: CHROME });
await captureTerminal(browser);
await captureViewer(browser);
await browser.close();
rmSync(FRAMES, { recursive: true, force: true });
