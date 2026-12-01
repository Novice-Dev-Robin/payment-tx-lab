import type { Dashboard } from '../types/payment'
import { won } from '../lib/format'
import Icon from './Icon'

interface Props { data: Dashboard; sample: boolean; onNormal: () => void; onRollback: () => void }
export default function WalletSummary({ data, sample, onNormal, onRollback }: Props) {
  return <section className="panel wallet-panel" aria-labelledby="wallet-title">
    <div className="section-heading"><h2 id="wallet-title">전체 가상 잔액</h2><span className="soft-tag">KRW · {sample ? '샘플' : '현재 잔액'}</span></div>
    <div className="total-balance">{won(data.totalBalance)}</div>
    <p className="section-description">구매자와 가맹점의 잔액 합계 · 누적 결제 금액과 다릅니다.</p>
    <div className="wallet-actions"><button className="button primary" onClick={onNormal}><Icon name="arrow" />정상 결제</button><button className="button secondary" onClick={onRollback}><Icon name="flask" />롤백 실험</button></div>
    <div className="wallets-heading"><h3>내 지갑</h3><span>{data.wallets.length}개 지갑 · 원화</span></div>
    <div className="wallet-grid">{data.wallets.map(wallet => <article className="wallet-card" key={wallet.id}>
      <div className="wallet-top"><span className="wallet-symbol"><Icon name="wallet" /></span><span>{wallet.name}</span></div>
      <strong className="balance">{won(wallet.balance)}</strong><span className="wallet-role">{wallet.role === 'BUYER' ? '구매자 · 보내는 지갑' : '가맹점 · 받는 지갑'}</span>
      <code title={wallet.id}>{wallet.id}</code>
    </article>)}</div>
    {!data.wallets.length && <p className="empty-state">지갑이 없습니다. 전용 테스트 환경에서 초기 데이터를 생성해 주세요.</p>}
  </section>
}
