import { onBeforeUnmount, ref, type Ref } from 'vue'

import { backoffDelay } from '../lib/backoff'

export type SocketStatus = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'

export interface LiveSocketOptions<T> {
  url: () => string | null
  onMessage: (message: T) => void
  onOpen?: () => void
}

export function wsUrl(path: string): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}${path}`
}

export function useLiveSocket<T>(options: LiveSocketOptions<T>) {
  const status: Ref<SocketStatus> = ref('idle')
  let socket: WebSocket | null = null
  let attempt = 0
  let timer: number | null = null
  let stopped = false

  function clearTimer() {
    if (timer !== null) {
      window.clearTimeout(timer)
      timer = null
    }
  }

  function scheduleReconnect() {
    if (stopped) return
    status.value = 'reconnecting'
    const delay = backoffDelay(attempt)
    attempt += 1
    timer = window.setTimeout(() => {
      timer = null
      connect()
    }, delay)
  }

  function connect() {
    if (stopped) return
    const path = options.url()
    if (!path) return
    status.value = attempt > 0 ? 'reconnecting' : 'connecting'
    try {
      socket = new WebSocket(wsUrl(path))
    } catch {
      scheduleReconnect()
      return
    }
    socket.onopen = () => {
      attempt = 0
      status.value = 'open'
      options.onOpen?.()
    }
    socket.onmessage = (event: MessageEvent<string>) => {
      try {
        options.onMessage(JSON.parse(event.data) as T)
      } catch (error) {
        console.error('socket message parse error', error)
      }
    }
    socket.onclose = () => {
      socket = null
      scheduleReconnect()
    }
    socket.onerror = () => {
      socket?.close()
    }
  }

  function start() {
    stopped = false
    clearTimer()
    attempt = 0
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return
    connect()
  }

  function stop() {
    stopped = true
    clearTimer()
    if (socket) {
      socket.onclose = null
      socket.onerror = null
      socket.onmessage = null
      socket.close()
      socket = null
    }
    status.value = 'closed'
  }

  onBeforeUnmount(stop)

  return { status, start, stop }
}
