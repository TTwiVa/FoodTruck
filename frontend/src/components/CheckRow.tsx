import type { Result } from '../types/status'

export default function CheckRow({ label, result }: { label: string, result: Result }) {
  return <div><dt>{label}</dt><dd data-ok={result === '정상'}>{result}</dd></div>
}
