// Remove named structures from a GLB so they are not in the file at all (not merely hidden).
// Used for structures whose source model may not be used commercially.
//   node strip.mjs in.glb out.glb names.json      (names.json: an array of the exact Z-Anatomy names to remove)
import { readFileSync } from 'node:fs';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { prune } from '@gltf-transform/functions';
import draco3d from 'draco3dgltf';

const [, , input, output, namesFile] = process.argv;
const drop = new Set(JSON.parse(readFileSync(namesFile, 'utf8')));
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'draco3d.decoder': await draco3d.createDecoderModule(), 'draco3d.encoder': await draco3d.createEncoderModule() });
const doc = await io.read(input);
let removed = 0;
for (const node of doc.getRoot().listNodes()) {
  const name = (node.getExtras() || {}).za_name || node.getName();
  if (drop.has(name)) { node.dispose(); removed++; }
}
await doc.transform(prune());                                   // geometry and materials nothing uses any more go too
for (const ext of doc.getRoot().listExtensionsUsed()) if (ext.extensionName === 'KHR_draco_mesh_compression') ext.dispose();   // written plain; compressed again afterwards
await io.write(output, doc);
console.log(`removed ${removed} of ${drop.size} named structures`);
