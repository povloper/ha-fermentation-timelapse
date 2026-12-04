import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const archivePath = path.join(root, 'ha-fermentation-timelapse.zip');
const releaseItems = [
  'custom_components/fermentation_timelapse',
  'hacs.json',
  'README.md',
  'docs/guia-blink-outdoor-4.md',
  'docs/mesura-creixement.md',
  'LICENSE',
  'CHANGELOG.md',
];

function crc32(bytes) {
  let crc = ~0;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  return (~crc) >>> 0;
}

const files = [];
function walk(directory) {
  for (const name of fs.readdirSync(directory).sort()) {
    const fullPath = path.join(directory, name);
    const info = fs.statSync(fullPath);
    if (info.isDirectory()) walk(fullPath);
    else if (!fullPath.includes(`${path.sep}__pycache__${path.sep}`) && !fullPath.endsWith('.pyc')) files.push(fullPath);
  }
}
for (const item of releaseItems) {
  const fullPath = path.join(root, item);
  if (fs.statSync(fullPath).isDirectory()) walk(fullPath);
  else files.push(fullPath);
}
files.sort((a, b) => {
  const left = path.relative(root, a);
  const right = path.relative(root, b);
  return left < right ? -1 : left > right ? 1 : 0;
});

const localParts = [];
const centralParts = [];
let localOffset = 0;
const dosTime = 0;
const dosDate = ((2026 - 1980) << 9) | (1 << 5) | 1;
for (const fullPath of files) {
  const relativeName = path.relative(root, fullPath).split(path.sep).join('/');
  const name = Buffer.from(relativeName);
  const content = fs.readFileSync(fullPath);
  const checksum = crc32(content);
  const localHeader = Buffer.alloc(30);
  localHeader.writeUInt32LE(0x04034b50, 0);
  localHeader.writeUInt16LE(20, 4);
  localHeader.writeUInt16LE(0x800, 6);
  localHeader.writeUInt16LE(0, 8);
  localHeader.writeUInt16LE(dosTime, 10);
  localHeader.writeUInt16LE(dosDate, 12);
  localHeader.writeUInt32LE(checksum, 14);
  localHeader.writeUInt32LE(content.length, 18);
  localHeader.writeUInt32LE(content.length, 22);
  localHeader.writeUInt16LE(name.length, 26);
  localParts.push(localHeader, name, content);

  const centralHeader = Buffer.alloc(46);
  centralHeader.writeUInt32LE(0x02014b50, 0);
  centralHeader.writeUInt16LE(20, 4);
  centralHeader.writeUInt16LE(20, 6);
  centralHeader.writeUInt16LE(0x800, 8);
  centralHeader.writeUInt16LE(0, 10);
  centralHeader.writeUInt16LE(dosTime, 12);
  centralHeader.writeUInt16LE(dosDate, 14);
  centralHeader.writeUInt32LE(checksum, 16);
  centralHeader.writeUInt32LE(content.length, 20);
  centralHeader.writeUInt32LE(content.length, 24);
  centralHeader.writeUInt16LE(name.length, 28);
  centralHeader.writeUInt32LE(localOffset, 42);
  centralParts.push(centralHeader, name);
  localOffset += localHeader.length + name.length + content.length;
}

const centralSize = centralParts.reduce((sum, part) => sum + part.length, 0);
const end = Buffer.alloc(22);
end.writeUInt32LE(0x06054b50, 0);
end.writeUInt16LE(files.length, 8);
end.writeUInt16LE(files.length, 10);
end.writeUInt32LE(centralSize, 12);
end.writeUInt32LE(localOffset, 16);
fs.writeFileSync(archivePath, Buffer.concat([...localParts, ...centralParts, end]));
console.log(archivePath);
