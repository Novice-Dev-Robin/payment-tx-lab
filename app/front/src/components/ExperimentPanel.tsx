import type { Experiment, Payment, PaymentGateway, Wallet } from '../types/payment'
import { parseAmount, won } from '../lib/format'
import Icon from './Icon'

interface Props {
  wallets: Wallet[]
  selected: Payment | null
  gateway: PaymentGateway
  busy: boolean
  unresolved: boolean
  amount: string
  experiment: Experiment
  adminActive: boolean
  onAdmin: () => void
  onAmountChange: (amount: string) => void
  onExperimentChange: (experiment: Experiment) => void
  onRun: (experiment: Experiment) => void
  onReplay: () => void
  onReset: () => void
}
export default function ExperimentPanel(props: Props) {
  const { wallets, selected, gateway, busy, unresolved, amount, experiment } = props
  const buyer = wallets.find(wallet => wallet.role === 'BUYER')
  const merchant = wallets.find(wallet => wallet.role === 'MERCHANT')
  const parsedAmount = parseAmount(amount)
  const disabled = !gateway.canWrite || busy || unresolved
  const canSend = !disabled && parsedAmount !== null && !!buyer && !!merchant && buyer.id !== merchant.id
  const explanation = gateway.mode === 'sample'
    ? '샘플은 조회 전용입니다. 실제 결제·재요청·초기화는 API 모드에서 사용할 수 있습니다.'
    : unresolved ? '미확정 요청의 결과를 먼저 확인해 주세요.' : props.adminActive ? '관리자 모드가 켜져 있습니다. 서버 권한은 실행 시 확인합니다.' : '오류 주입과 초기화는 관리자 모드를 켠 뒤 사용할 수 있습니다.'

  return <section className="panel experiment-panel section-anchor" id="experiment" tabIndex={-1} aria-labelledby="experiment-title">
    <div className="section-heading"><div><span className="eyebrow">PAYMENT EXPERIMENT</span><h2 id="experiment-title">결제 실행 설정</h2></div><button type="button" className={`button admin-toggle${props.adminActive ? ' is-active' : ''}`} aria-pressed={props.adminActive} disabled={busy || !gateway.testActionsAvailable} onClick={props.onAdmin} title={gateway.mode === 'sample' ? '샘플은 조회 전용입니다.' : !gateway.testActionsAvailable ? '서버 또는 프런트 설정에서 테스트 기능이 꺼져 있습니다.' : props.adminActive ? '관리자 모드 끄기' : '관리자 모드 켜기'}><Icon name="shield" />관리자 {props.adminActive ? '켜짐' : '꺼짐'}</button></div>
    {gateway.mode === 'api' && !gateway.testActionsAvailable && <p className="admin-unavailable">서버 또는 프런트 설정에서 테스트 기능이 꺼져 있습니다.</p>}
    <div className="experiment-layout">
      <form onSubmit={event => { event.preventDefault(); if (canSend) props.onRun(experiment) }}>
        <div className="route"><span><span className="route-dot" />구매자</span><Icon name="arrow" /><span><span className="route-dot merchant-dot" />가맹점</span></div>
        <label className="field-label" htmlFor="amount">결제 금액</label>
        <div className="amount-field"><input id="amount" inputMode="numeric" autoComplete="off" value={amount} onChange={event => props.onAmountChange(event.target.value)} aria-invalid={parsedAmount === null} aria-describedby="amount-help" /><span>원</span></div>
        <p className={`field-help ${parsedAmount === null ? 'input-error' : ''}`} id="amount-help">{parsedAmount === null ? '1~1,000,000,000원 범위의 정수를 입력해 주세요.' : '새 결제마다 새로운 요청 키를 생성합니다.'}</p>
        <fieldset className="experiment-options"><legend>실행 옵션</legend>
          <label className={`option ${experiment === 'NORMAL' ? 'chosen' : ''}`}><input type="radio" name="experiment" checked={experiment === 'NORMAL'} onChange={() => props.onExperimentChange('NORMAL')} /><span><strong>정상 결제</strong><small>금액 이동 후 결과 확인</small></span></label>
          <label className={`option ${experiment === 'FAIL_AFTER_DEBIT' ? 'chosen' : ''}`}><input type="radio" name="experiment" checked={experiment === 'FAIL_AFTER_DEBIT'} disabled={gateway.mode !== 'sample' && !gateway.testActionsEnabled} onChange={() => props.onExperimentChange('FAIL_AFTER_DEBIT')} /><span><strong>중간 오류 주입 <em>TEST</em></strong><small>구매자 차감 SQL 직후 오류 · 롤백 확인</small></span></label>
        </fieldset>
        <button className="button primary full-width" type="submit" disabled={!canSend || (experiment === 'FAIL_AFTER_DEBIT' && !gateway.testActionsEnabled)}>{busy ? '요청 결과 확인 중…' : experiment === 'NORMAL' ? '정상 결제 실행' : '롤백 실험 실행'}<Icon name="arrow" /></button>
      </form>
      <div className="replay-block"><span className="eyebrow">IDEMPOTENCY</span><h3>같은 키, 같은 요청</h3><p>선택한 결제의 금액·지갑·오류 옵션·요청 키를 고정합니다. 왼쪽의 금액 입력값은 재요청에 사용하지 않습니다.</p>
        {selected ? <div className="selected-request"><span>선택한 요청 키</span><code>{selected.requestKey}</code><strong>{won(selected.amount)}</strong><small>{selected.experiment === 'NORMAL' ? '정상 결제 옵션' : '오류 주입 옵션'}</small></div> : <div className="selected-request muted">목록에서 결제를 선택해 주세요.</div>}
        <button className="button secondary full-width" disabled={disabled || !selected || (selected.experiment === 'FAIL_AFTER_DEBIT' && !gateway.testActionsEnabled)} onClick={props.onReplay}><Icon name="arrows" />선택한 결제 재요청</button>
        <p className="read-only-note"><Icon name="info" />{explanation}</p>
        <button className="reset-link" onClick={props.onReset} disabled={disabled || !gateway.testActionsEnabled}><Icon name="reset" />테스트 데이터 초기화</button>
      </div>
    </div>
  </section>
}
