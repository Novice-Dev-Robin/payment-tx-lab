import type { PaymentStatus } from '../types/payment'
import { statusLabels } from '../lib/format'

export default function StatusBadge({ status }: { status: PaymentStatus }) {
  return <span className={`badge status-${status.toLowerCase()}`}><span className="status-dot" />{statusLabels[status]}</span>
}
