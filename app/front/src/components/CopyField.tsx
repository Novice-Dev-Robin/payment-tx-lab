import { useEffect, useState } from 'react'
import Icon from './Icon'

export default function CopyField({ label, value }: { label: string; value: string }) {
  const [result, setResult] = useState<'idle' | 'copied' | 'error'>('idle')
  useEffect(() => { setResult('idle') }, [value])
  useEffect(() => {
    if (result === 'idle') return
    const timer = setTimeout(() => setResult('idle'), 2500)
    return () => clearTimeout(timer)
  }, [result])

  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setResult('copied')
    } catch {
      // HTTP 개발 환경이나 Clipboard API 제한 시 사용자 클릭 안에서 복사한다.
      const activeElement = document.activeElement
      const field = document.createElement('textarea')
      field.value = value
      field.readOnly = true
      field.setAttribute('aria-hidden', 'true')
      field.style.cssText = 'position:fixed;left:-9999px;top:0'
      document.body.append(field)
      field.select()
      try { setResult(document.execCommand('copy') ? 'copied' : 'error') }
      catch { setResult('error') }
      finally { field.remove(); if (activeElement instanceof HTMLElement) activeElement.focus({ preventScroll: true }) }
    }
  }
  return <div className="copy-field">
    <div className="copy-label"><span>{label}</span><button type="button" className="icon-button copy-button" onClick={() => void copy()} aria-label={`${label} 복사`}><Icon name={result === 'copied' ? 'check' : 'copy'} /></button></div>
    <code>{value}</code>
    <span className={result === 'error' ? 'copy-feedback' : 'sr-only'} role="status">{result === 'copied' ? `${label} 복사 완료` : result === 'error' ? '복사할 수 없습니다. 텍스트를 선택해 복사해 주세요.' : ''}</span>
  </div>
}
