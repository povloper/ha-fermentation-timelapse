import fs from 'node:fs';

const manifestPath = 'webapp/frontend/package.json';
const lockPath = 'webapp/frontend/package-lock.json';
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(manifest.version);
if (!match) throw new Error(`Expected a stable semantic version, got ${manifest.version}`);
manifest.version = `${match[1]}.${match[2]}.${Number(match[3]) + 1}`;
fs.writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`);

if (fs.existsSync(lockPath)) {
  const lock = JSON.parse(fs.readFileSync(lockPath, 'utf8'));
  lock.version = manifest.version;
  lock.packages[''].version = manifest.version;
  fs.writeFileSync(lockPath, `${JSON.stringify(lock, null, 2)}\n`);
}
console.log(`Web app version: ${manifest.version}`);
