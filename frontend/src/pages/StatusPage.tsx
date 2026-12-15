import CheckRow from '../components/CheckRow'
import { useStatus } from '../hooks/useStatus'

export default function StatusPage({ title }: { title: string }) {
  const { status, retry } = useStatus()
  return <section>
    <small>PHASE 01 · {title}</small>
    <h1>서비스 연결 확인</h1>
    <p>개발용 화면입니다. 주문은 아직 받지 않습니다.</p>
    <dl aria-live="polite">
      <CheckRow label="API 서버" result={status.health} />
      <CheckRow label="데이터베이스" result={status.ready} />
    </dl>
    <button onClick={retry}>다시 확인</button>
  </section>
}
