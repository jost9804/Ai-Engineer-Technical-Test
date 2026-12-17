import { expect, test } from '@playwright/test'

test('a fair fee is refunded in two clicks', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /Overdraft fee refund/ }).click()

  // The agent runs as soon as the request is opened.
  await expect(page.getByRole('heading', { name: 'Refund $35.00' })).toBeVisible()
  await expect(page.getByText('Ready to decide').first()).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'Reply to the member' })).toHaveValue(
    /Hi Maria,[\s\S]*\$35\.00 fee/,
  )

  await page.getByRole('button', { name: 'Refund $35.00 and send' }).click()

  const decision = page.getByRole('region', { name: 'Decision' })
  await expect(decision).toContainText('Refund of $35.00 posted to Everyday Checking ••0001')
  await expect(decision).toContainText('Ledger reference')
  const history = page.getByRole('region', { name: 'History' })
  await expect(history).toContainText('The assistant recommended: refund $35.00.')
  await expect(history).toContainText('Staff S001 approved the recommendation.')
  await expect(page.getByRole('tab', { name: /Decided 1/ })).toBeVisible()
})

test('with the model down, the rules still run and staff write the reply', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /Why was I charged/ }).click()

  await expect(page.getByRole('heading', { name: "Don't refund" })).toBeVisible()
  await expect(page.getByText('Needs your review').first()).toBeVisible()
  // The fake model answers 529 for this member: the reason must come from that outage.
  await expect(
    page.getByText(/Couldn't read the message automatically.*returned an error \(529\)/),
  ).toBeVisible()
  await expect(page.getByText(/No draft: the language model isn't available/)).toBeVisible()

  await page
    .getByRole('textbox', { name: 'Reply to the member' })
    .fill('Hi Aisha, the fee was correct because no deposit arrived that day. Member Services')
  await page.getByRole('button', { name: 'Send reply' }).click()

  await expect(page.getByRole('region', { name: 'Decision' })).toContainText('Hi Aisha')
  await expect(page.getByRole('region', { name: 'History' })).toContainText(
    'Staff S001 edited the reply and approved it.',
  )
})
