// Render only the occupied frames. The browser receives text and numbers, no footage.
import {bundle} from '@remotion/bundler';
import {renderFrames, selectComposition} from '@remotion/renderer';
import {appendFileSync, existsSync, readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {availableParallelism, cpus} from 'node:os';

const dir = process.argv[2];
const inputProps = JSON.parse(readFileSync(path.join(dir, 'job.json'), 'utf8'));
const browserExecutable = [
  process.env.FILMCUT_CHROME,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium',
  ...[process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA]
    .filter(Boolean).flatMap(base => ['Google/Chrome/Application/chrome.exe',
      'Microsoft/Edge/Application/msedge.exe'].map(name => path.join(base, name))),
].find(file => file && existsSync(file));

// Detect a stalled browser without limiting the total duration of a long render.
let watchdog;
function heartbeat(stage) {
  clearTimeout(watchdog);
  watchdog = setTimeout(() => {
    console.error('Remotion 长时间没有响应，请检查浏览器与磁盘空间。阶段 ' + stage);
    process.exit(1);
  }, process.env.GITHUB_ACTIONS ? 60000 : 180000);
}
async function main() {
  heartbeat('打包模板');
  if (!browserExecutable) throw Error('未找到 Chrome 或 Edge，请用 FILMCUT_CHROME 指定浏览器程序路径');
  const serveUrl = await bundle({
    entryPoint: path.resolve('cards.jsx'), outDir: path.join(dir, 'bundle'),
    publicDir: null, gitSource: null,
  });
  const options = {serveUrl, inputProps, browserExecutable, logLevel: 'error'};
  heartbeat('读取模板');
  const composition = await selectComposition({...options, id: 'FilmCut'});
  const frames = inputProps.cards.flatMap(({start, count}) =>
    Array.from({length: count}, (_, i) => start + i));
  heartbeat('启动浏览器');
  const progress = done => {
    heartbeat('生成动画帧 ' + done);
    if (process.argv[3] && (done % inputProps.fps === 0 || done === frames.length)) {
      appendFileSync(process.argv[3], JSON.stringify({
        version: path.basename(path.dirname(dir)), motion: done, total: frames.length,
      }) + '\n');
    }
  };
  const rendered = await renderFrames({
    ...options, composition, frames, outputDir: null, imageFormat: 'png',
    muted: true,
    concurrency: Math.min(availableParallelism(), cpus().length || 1,
      composition.width * composition.height > 3000000 ? 2 : 3),
    onStart: () => progress(0), onFrameUpdate: progress,
    onFrameBuffer: (buffer, frame) => writeFileSync(path.join(dir, frame + '.png'), buffer),
  });
  heartbeat('清理临时资源');
  await rendered.cleanup();
}
main().then(() => process.exit(0)).catch(err => {
  console.error(err.stack || err);
  console.error(String(err.message || err).split('\n')[0]);
  process.exit(1);
});
