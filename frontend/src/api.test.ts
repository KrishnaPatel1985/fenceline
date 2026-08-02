// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from 'vitest'
import { sendMessages } from './api.ts'

describe('sendMessages', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('passes the caller AbortSignal to fetch', async () => {
    const controller = new AbortController()
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        choices: [],
        fenceline: {},
      }),
    })
    vi.stubGlobal('fetch', fetchMock)

    await sendMessages(
      [{ role: 'user', content: 'hello' }],
      undefined,
      controller.signal,
    )

    expect(fetchMock).toHaveBeenCalledOnce()
    expect(fetchMock.mock.calls[0][1]).toMatchObject({
      signal: controller.signal,
    })
  })
})
