// @vitest-environment jsdom

import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChatCompletionResponse, ChatMessage } from './api.ts'
import App from './App.tsx'

const { sendMessagesMock } = vi.hoisted(() => ({
  sendMessagesMock: vi.fn(),
}))

vi.mock('./api.ts', async () => {
  const actual = await vi.importActual<typeof import('./api.ts')>('./api.ts')
  return {
    ...actual,
    sendMessages: sendMessagesMock,
  }
})

const RAW_SECRET = 'AKIAIOSFODNN7EXAMPLE'

function gatewayResponse(content: string): ChatCompletionResponse {
  const redactedPrompt = content.replaceAll(RAW_SECRET, '[AWS_KEY_1]')

  return {
    choices: [
      {
        message: {
          role: 'assistant',
          content: `Assistant reply to: ${content}`,
        },
      },
    ],
    fenceline: {
      verdict: redactedPrompt === content ? 'ALLOW' : 'REDACT',
      redacted_prompt: redactedPrompt,
      findings:
        redactedPrompt === content
          ? []
          : [
              {
                risk_type: 'secret',
                severity: 'high',
                detector: 'regex',
                description: 'AWS access key detected.',
                placeholder: '[AWS_KEY_1]',
              },
            ],
      input_hash: 'test-hash',
      latency_ms: 1,
      model: 'test-model',
      mode: 'test',
    },
    fenceline_unrestored_content: `Wire reply to: ${redactedPrompt}`,
  }
}

function newestUserContent(messages: ChatMessage[]) {
  return [...messages]
    .reverse()
    .find((message) => message.role === 'user')?.content ?? ''
}

async function sendPrompt(
  user: ReturnType<typeof userEvent.setup>,
  content: string,
) {
  const composer = screen.getByLabelText('Message')
  await user.clear(composer)
  await user.type(composer, content)
  await user.keyboard('{Enter}')
  await screen.findByText(`Assistant reply to: ${content}`)
}

describe('chat input and history controls', () => {
  beforeEach(() => {
    sendMessagesMock.mockReset()
    sendMessagesMock.mockImplementation(async (messages: ChatMessage[]) =>
      gatewayResponse(newestUserContent(messages)),
    )
  })

  afterEach(() => {
    cleanup()
  })

  it('inserts a newline with Shift+Enter and sends with Enter', async () => {
    const user = userEvent.setup()
    render(<App />)

    const composer = screen.getByLabelText('Message') as HTMLTextAreaElement
    expect(composer.tagName).toBe('TEXTAREA')

    await user.type(composer, 'line one')
    await user.keyboard('{Shift>}{Enter}{/Shift}')
    await user.type(composer, 'line two')

    expect(composer.value).toBe('line one\nline two')
    expect(sendMessagesMock).not.toHaveBeenCalled()

    await user.keyboard('{Enter}')

    await waitFor(() => expect(sendMessagesMock).toHaveBeenCalledTimes(1))
    expect(sendMessagesMock.mock.calls[0][0]).toEqual([
      { role: 'user', content: 'line one\nline two' },
    ])
  })

  it('aborts an in-flight request, restores its draft, and leaves no wire trace', async () => {
    const user = userEvent.setup()
    sendMessagesMock.mockImplementationOnce(
      (
        _messages: ChatMessage[],
        _model: string | undefined,
        signal: AbortSignal,
      ) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener('abort', () => {
            const error = new Error('Request aborted')
            error.name = 'AbortError'
            reject(error)
          })
        }),
    )
    render(<App />)

    const cancelledText = `debug ${RAW_SECRET}`
    const composer = screen.getByLabelText('Message')
    await user.type(composer, cancelledText)
    await user.keyboard('{Enter}')

    const stopButton = await screen.findByRole('button', { name: 'Stop' })
    const signal = sendMessagesMock.mock.calls[0][2] as AbortSignal
    await user.click(stopButton)

    expect(signal.aborted).toBe(true)
    expect((screen.getByLabelText('Message') as HTMLTextAreaElement).value).toBe(
      cancelledText,
    )
    expect(screen.getByRole('list', { name: 'Conversation' }).children).toHaveLength(
      0,
    )

    await user.clear(screen.getByLabelText('Message'))
    await user.type(screen.getByLabelText('Message'), 'new request')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(sendMessagesMock).toHaveBeenCalledTimes(2))

    const nextRequest = sendMessagesMock.mock.calls[1][0] as ChatMessage[]
    expect(nextRequest).toEqual([{ role: 'user', content: 'new request' }])
    expect(JSON.stringify(nextRequest)).not.toContain(cancelledText)
  })

  it('edits the second turn and removes later turns from display and wire history', async () => {
    const user = userEvent.setup()
    render(<App />)

    await sendPrompt(user, 'turn 1')
    await sendPrompt(user, 'turn 2')
    await sendPrompt(user, 'turn 3')
    await sendPrompt(user, 'turn 4')

    await user.click(screen.getAllByRole('button', { name: 'Edit' })[1])
    const editor = screen.getByLabelText('Edit message')
    await user.clear(editor)
    await user.type(editor, 'turn 2 edited')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await screen.findByText('Assistant reply to: turn 2 edited')

    expect(screen.queryByText('turn 3')).toBeNull()
    expect(screen.queryByText('turn 4')).toBeNull()
    expect(screen.queryByText('Assistant reply to: turn 3')).toBeNull()
    expect(screen.queryByText('Assistant reply to: turn 4')).toBeNull()

    const editRequest = sendMessagesMock.mock.calls[4][0] as ChatMessage[]
    expect(editRequest).toEqual([
      { role: 'user', content: 'turn 1' },
      { role: 'assistant', content: 'Wire reply to: turn 1' },
      { role: 'user', content: 'turn 2 edited' },
    ])

    await sendPrompt(user, 'after edit')
    const requestAfterEdit = sendMessagesMock.mock.calls[5][0] as ChatMessage[]
    expect(requestAfterEdit).toEqual([
      { role: 'user', content: 'turn 1' },
      { role: 'assistant', content: 'Wire reply to: turn 1' },
      { role: 'user', content: 'turn 2 edited' },
      { role: 'assistant', content: 'Wire reply to: turn 2 edited' },
      { role: 'user', content: 'after edit' },
    ])
    expect(requestAfterEdit.some((message) => message.content === 'turn 3')).toBe(
      false,
    )
    expect(requestAfterEdit.some((message) => message.content === 'turn 4')).toBe(
      false,
    )
  })

  it('retries a user turn unchanged after truncating later display and wire history', async () => {
    const user = userEvent.setup()
    render(<App />)

    await sendPrompt(user, 'retry turn 1')
    await sendPrompt(user, 'retry turn 2')
    await sendPrompt(user, 'retry turn 3')

    await user.click(screen.getAllByRole('button', { name: 'Retry' })[1])
    await waitFor(() => expect(sendMessagesMock).toHaveBeenCalledTimes(4))

    const retryRequest = sendMessagesMock.mock.calls[3][0] as ChatMessage[]
    expect(retryRequest).toEqual([
      { role: 'user', content: 'retry turn 1' },
      { role: 'assistant', content: 'Wire reply to: retry turn 1' },
      { role: 'user', content: 'retry turn 2' },
    ])
    expect(screen.queryByText('retry turn 3')).toBeNull()
  })

  it('copies the selected user message', async () => {
    const user = userEvent.setup()
    render(<App />)

    await sendPrompt(user, 'copy this message')
    const clipboardSpy = vi.spyOn(navigator.clipboard, 'writeText')
    await user.click(screen.getByRole('button', { name: 'Copy' }))

    expect(clipboardSpy).toHaveBeenCalledWith('copy this message')
    expect(screen.getByRole('button', { name: 'Copied' })).not.toBeNull()
  })

  it('uses only redacted prior user text in a multi-turn wire request', async () => {
    const user = userEvent.setup()
    render(<App />)

    await sendPrompt(user, `my key is ${RAW_SECRET}`)
    await sendPrompt(user, 'why is it failing?')

    const secondRequest = sendMessagesMock.mock.calls[1][0] as ChatMessage[]
    expect(secondRequest).toEqual([
      { role: 'user', content: 'my key is [AWS_KEY_1]' },
      {
        role: 'assistant',
        content: 'Wire reply to: my key is [AWS_KEY_1]',
      },
      { role: 'user', content: 'why is it failing?' },
    ])
    expect(JSON.stringify(secondRequest)).not.toContain(RAW_SECRET)
  })
})
