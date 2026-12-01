import { useEffect, useRef } from 'react'

export default function ResetDialog({ busy, onCancel, onConfirm }: { busy: boolean; onCancel: () => void; onConfirm: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { const dialog = ref.current; dialog?.showModal(); return () => dialog?.close() }, [])
  return <dialog ref={ref} className="reset-dialog" aria-labelledby="reset-title" aria-describedby="reset-description" onCancel={event => { event.preventDefault(); if (!busy) onCancel() }}>
    <span className="eyebrow">TEST ENVIRONMENT ONLY</span><h2 id="reset-title">테스트 데이터를 초기화할까요?</h2><p id="reset-description">대상은 현재 API 서버가 연결한 전용 테스트 DB입니다. wallets·payments·transfers·payment_attempts 전체를 삭제하고, 구매자 100,000원·가맹점 0원의 새 지갑을 생성합니다. 기록·증빙 보존이 필요하면 먼저 별도 백업해 주세요.</p><div className="dialog-actions"><button className="button secondary" autoFocus disabled={busy} onClick={onCancel}>취소</button><button className="button danger" disabled={busy} onClick={onConfirm}>{busy ? '초기화 중…' : '초기화 확인'}</button></div>
  </dialog>
}
