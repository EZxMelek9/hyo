import fs from 'fs';

const filePath = '/src/App.tsx';
const content = fs.readFileSync(filePath, 'utf-8');
const lines = content.split('\n');

// Lines are 1-indexed, so index is line - 1
const startIdx = 3666; // Line 3667 (0-based: 3666)
const endIdx = 4140;   // Line 4141 (0-based: 4140)

console.log('Validating start line:', lines[startIdx]);
console.log('Validating end line:', lines[endIdx]);

if (lines[startIdx].includes('hidden') && lines[endIdx].trim() === '</div>') {
  lines.splice(startIdx, endIdx - startIdx + 1);
  fs.writeFileSync(filePath, lines.join('\n'), 'utf-8');
  console.log('Surgically pruned lines successfully!');
} else {
  console.error('Validation failed! Start or end line did not match expectation.');
}
