// Render only the occupied frames. The browser receives text and numbers, no footage.
import {bundle} from '@remotion/bundler';
import {renderFrames, selectComposition} from '@remotion/renderer';
import {appendFileSync, existsSync, readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';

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

async function main() {
  if (!browserExecutable) throw Error('未找到 Chrome 或 Edge，请用 FILMCUT_CHROME 指定浏览器程序路径');
  const serveUrl = await bundle({
    entryPoint: path.resolve('cards.jsx'), outDir: path.join(dir, 'bundle'),
    publicDir: null, gitSource: null,
  });
  const options = {serveUrl, inputProps, browserExecutable, logLevel: 'error'};
  const composition = await selectComposition({...options, id: 'FilmCut'});
  const frames = inputProps.cards.flatMap(({start, count}) =>
    Array.from({length: count}, (_, i) => start + i));
  const progress = done => {
    if (process.argv[3] && (done % inputProps.fps === 0 || done === frames.length)) {
      appendFileSync(process.argv[3], JSON.stringify({
        version: path.basename(path.dirname(dir)), motion: done, total: frames.length,
      }) + '\n');
    }
  };
  const rendered = await renderFrames({
    ...options, composition, frames, outputDir: null, imageFormat: 'png',
    muted: true, concurrency: composition.width * composition.height > 3000000 ? 2 : 3,
    onStart: () => progress(0), onFrameUpdate: progress,
    onFrameBuffer: (buffer, frame) => writeFileSync(path.join(dir, frame + '.png'), buffer),
  });
  await rendered.cleanup();
}
main().catch(err => {
  console.error(err.stack || err);
  console.error(String(err.message || err).split('\n')[0]);
  process.exitCode = 1;
});
