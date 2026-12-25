import { useEffect, useRef, useState } from 'react'

export function useExpandedPanel() {
  const panel = useRef<HTMLElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const [expanded, setExpanded] = useState<'fullscreen' | 'overlay'>()

  useEffect(() => {
    function sync() {
      const active = document.fullscreenElement === panel.current
      setExpanded(mode => active ? 'fullscreen' : mode === 'fullscreen' ? undefined : mode)
      requestAnimationFrame(() => toggle.current?.focus({ preventScroll: true }))
    }
    document.addEventListener('fullscreenchange', sync)
    return () => document.removeEventListener('fullscreenchange', sync)
  }, [])

  useEffect(() => {
    if (expanded !== 'overlay' || !panel.current) return
    const siblings: HTMLElement[] = []
    for (let child: HTMLElement | null = panel.current; child && child !== document.body; child = child.parentElement) {
      for (const sibling of child.parentElement?.children ?? []) {
        if (sibling instanceof HTMLElement && sibling !== child && !sibling.inert && sibling.tagName !== 'DIALOG') {
          sibling.inert = true
          siblings.push(sibling)
        }
      }
    }
    const oldOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    function escape(event: KeyboardEvent) {
      if (event.defaultPrevented || event.key !== 'Escape' || panel.current?.hasAttribute('data-editing') || document.querySelector('dialog[open]')) return
      event.preventDefault()
      setExpanded(undefined)
      requestAnimationFrame(() => toggle.current?.focus({ preventScroll: true }))
    }
    window.addEventListener('keydown', escape)
    return () => {
      window.removeEventListener('keydown', escape)
      document.body.style.overflow = oldOverflow
      for (const sibling of siblings) sibling.inert = false
    }
  }, [expanded])

  async function flip() {
    const element = panel.current
    if (!element) return
    if (document.fullscreenElement === element) {
      await document.exitFullscreen()
    } else if (expanded === 'overlay') {
      setExpanded(undefined)
    } else {
      if (element.requestFullscreen) {
        try {
          await element.requestFullscreen()
          return
        } catch {
          // Browser embeds and some mobile browsers restrict fullscreen.
        }
      }
      setExpanded('overlay')
    }
    toggle.current?.focus({ preventScroll: true })
  }
  return { panel, toggle, expanded, flip }
}
