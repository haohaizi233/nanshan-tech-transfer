import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const rootDir = path.resolve(__dirname, '..')
const dtsPath = path.join(rootDir, 'src', 'types', 'api-generated.d.ts')
const contractsPath = path.join(rootDir, 'src', 'api', 'typedContracts.js')

if (!fs.existsSync(dtsPath)) {
  console.error('API_TYPES_CHECK=FAIL missing src/types/api-generated.d.ts')
  process.exit(1)
}
if (!fs.existsSync(contractsPath)) {
  console.error('API_TYPES_CHECK=FAIL missing src/api/typedContracts.js')
  process.exit(1)
}

const dtsContent = fs.readFileSync(dtsPath, 'utf8')
const contractsContent = fs.readFileSync(contractsPath, 'utf8')

const requiredInterfaces = ['AchievementCreateRequest', 'DemandCreateRequest', 'AiChatRequest', 'AiMatchRequest']
for (const name of requiredInterfaces) {
  if (!dtsContent.includes(`export interface ${name}`)) {
    console.error(`API_TYPES_CHECK=FAIL missing interface ${name} in api-generated.d.ts`)
    process.exit(1)
  }
  if (!contractsContent.includes(name)) {
    console.error(`API_TYPES_CHECK=FAIL typedContracts.js does not reference ${name}`)
    process.exit(1)
  }
}

console.log(`API_TYPES_CHECK=PASS interfaces=${requiredInterfaces.length}`)
