import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { bundle } from '@remotion/bundler';
import { renderMedia, selectComposition } from '@remotion/renderer';

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const frontendDirectory = path.resolve(scriptDirectory, '..');
const [inputPath, outputPath, publicDirectory, bundleCacheRoot] = process.argv.slice(2);

if (!inputPath || !outputPath || !publicDirectory || !bundleCacheRoot) {
  throw new Error('Expected input JSON, output MP4, public assets directory, and bundle cache paths.');
}

const inputProps = JSON.parse(await readFile(inputPath, 'utf8'));
const staticRoot = path.resolve(publicDirectory);
const cacheRoot = path.resolve(bundleCacheRoot);
const entryPoint = path.join(frontendDirectory, 'src', 'remotion', 'entry.tsx');

async function sourceFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(entries.map(async (entry) => {
    const entryPath = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(entryPath);
    return /\.(?:ts|tsx)$/.test(entry.name) ? [entryPath] : [];
  }));
  return nested.flat();
}

const hash = createHash('sha256');
const filesToHash = [
  ...(await sourceFiles(path.join(frontendDirectory, 'src'))),
  path.join(frontendDirectory, 'package.json'),
  path.join(frontendDirectory, 'package-lock.json'),
  fileURLToPath(import.meta.url),
].sort();
for (const file of filesToHash) {
  hash.update(path.relative(frontendDirectory, file));
  hash.update(await readFile(file));
}
const bundleHash = hash.digest('hex');
const bundleDirectory = path.join(cacheRoot, bundleHash);
const bundleMarker = path.join(bundleDirectory, '.ready');

await mkdir(cacheRoot, { recursive: true });
let serveUrl;
try {
  await readFile(bundleMarker, 'utf8');
  serveUrl = bundleDirectory;
} catch {
  await rm(bundleDirectory, { recursive: true, force: true });
  serveUrl = await bundle({
    entryPoint,
    rootDir: frontendDirectory,
    publicDir: null,
    outDir: bundleDirectory,
  });
  await writeFile(bundleMarker, bundleHash, 'utf8');
}

const assetsServer = createServer((request, response) => {
  let requestPath;
  try {
    requestPath = decodeURIComponent(new URL(request.url || '/', 'http://localhost').pathname);
  } catch {
    response.writeHead(400).end();
    return;
  }
  const assetPath = path.resolve(staticRoot, `.${requestPath}`);
  if (!assetPath.startsWith(`${staticRoot}${path.sep}`)) {
    response.writeHead(404).end();
    return;
  }
  const contentType = assetPath.endsWith('.png')
    ? 'image/png'
    : /\.(?:jpe?g)$/i.test(assetPath)
      ? 'image/jpeg'
      : assetPath.endsWith('.webp')
        ? 'image/webp'
    : assetPath.endsWith('.svg')
      ? 'image/svg+xml'
      : assetPath.endsWith('.wav')
        ? 'audio/wav'
        : 'application/octet-stream';
  response.setHeader('Content-Type', contentType);
  createReadStream(assetPath)
    .on('error', () => response.writeHead(404).end())
    .pipe(response);
});

await new Promise((resolve, reject) => {
  assetsServer.once('error', reject);
  assetsServer.listen(0, '127.0.0.1', resolve);
});
const address = assetsServer.address();
if (!address || typeof address === 'string') throw new Error('Could not start the render asset server.');

for (const [key, relativePath] of Object.entries(inputProps.renderAssets || {})) {
  const encodedPath = relativePath.split('/').map(encodeURIComponent).join('/');
  inputProps.renderAssets[key] = `http://127.0.0.1:${address.port}/${encodedPath}`;
}

try {
  const composition = await selectComposition({
    serveUrl,
    id: 'ExplainMotionStoryboard',
    inputProps,
    logLevel: 'error',
  });

  await renderMedia({
    composition,
    serveUrl,
    codec: 'h264',
    pixelFormat: 'yuv420p',
    audioCodec: 'aac',
    outputLocation: outputPath,
    inputProps,
    logLevel: 'error',
    concurrency: 2,
  });
} finally {
  await new Promise((resolve, reject) => {
    assetsServer.close((error) => error ? reject(error) : resolve(undefined));
  });
}
