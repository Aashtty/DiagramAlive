import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined })
try {
  const base = process.env.DIAGRAMALIVE_URL || 'http://127.0.0.1:5173'
  await mkdir('docs/screenshots', { recursive: true })
  const desktop = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  await desktop.goto(base)
  await desktop.getByRole('heading', { name: 'Support ticket triage' }).waitFor()
  await desktop.evaluate(() => document.fonts.ready)
  await desktop.screenshot({ path: 'docs/screenshots/workspace.png', fullPage: true })
  await desktop.getByRole('button', { name: '1 item to review' }).click()
  await desktop.screenshot({ path: 'docs/screenshots/review.png', fullPage: true })
  await desktop.getByRole('button', { name: 'Switch to dark theme' }).click()
  await desktop.locator('html[data-theme="dark"]').waitFor()
  await desktop.getByRole('button', { name: 'Step details', exact: true }).click()
  await desktop.screenshot({ path: 'docs/screenshots/dark-reconstruction.png', fullPage: true })
  await desktop.getByRole('button', { name: 'Fullscreen reconstruction' }).click()
  await desktop.getByRole('button', { name: 'Exit fullscreen' }).waitFor()
  await desktop.waitForFunction(() => {
    const stage = document.querySelector('.graph-stage')
    const drawing = stage?.querySelector('svg.drawing')
    if (!(drawing instanceof SVGSVGElement) || !stage) return false
    const { width, height } = drawing.viewBox.baseVal
    return Math.abs(width / height - stage.clientWidth / stage.clientHeight) < .02
  })
  await desktop.screenshot({ path: 'docs/screenshots/fullscreen.png' })
  await desktop.getByRole('button', { name: 'Exit fullscreen' }).click()
  await desktop.getByRole('button', { name: 'Outline', exact: true }).click()
  await desktop.screenshot({ path: 'docs/screenshots/dark-outline.png', fullPage: true })
  const annotated = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  await annotated.goto(base)
  await annotated.getByRole('button', { name: 'Samples', exact: true }).click()
  await annotated.getByRole('button', { name: /Annotated request routing/ }).click()
  await annotated.evaluate(() => document.fonts.ready)
  await annotated.screenshot({ path: 'docs/screenshots/annotations.png', fullPage: true })
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, deviceScaleFactor: 1, hasTouch: true })
  await mobile.goto(base)
  await mobile.getByRole('button', { name: 'Outline', exact: true }).click()
  await mobile.evaluate(() => document.fonts.ready)
  await mobile.screenshot({ path: 'docs/screenshots/mobile-outline.png', fullPage: true })
} finally {
  await browser.close()
}
