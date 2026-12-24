import { useEffect, useRef, useState } from 'react'

const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000'
const UNAUTHORIZED = 4401

/** WebSocket authentifié, avec reconnexion automatique tant que la page est ouverte. */
export function useLiveSocket(path: string, token: string, onMessage: (data: any) => void) {
  const [connected, setConnected] = useState(false)
  const socketRef = useRef<WebSocket | null>(null)
  const handlerRef = useRef(onMessage)

  // Toujours appeler la dernière version du gestionnaire (pause, filtres, buffer à jour)
  useEffect(() => {
    handlerRef.current = onMessage
  })

  useEffect(() => {
    let closed = false
    let retry: ReturnType<typeof setTimeout> | undefined

    function open() {
      const socket = new WebSocket(`${WS_URL}${path}`)
      socketRef.current = socket
      socket.onopen = () => socket.send(JSON.stringify({ action: 'auth', token }))
      socket.onmessage = (event) => {
        if (closed) return
        const data = JSON.parse(event.data)
        if (data.type === 'connection') setConnected(true)
        handlerRef.current(data)
      }
      socket.onclose = (event) => {
        if (closed) return
        setConnected(false)
        if (event.code !== UNAUTHORIZED) retry = setTimeout(open, 3000)
      }
    }

    open()
    return () => {
      closed = true
      clearTimeout(retry)
      socketRef.current?.close()
    }
  }, [path, token])

  function send(message: object) {
    if (socketRef.current?.readyState === WebSocket.OPEN) socketRef.current.send(JSON.stringify(message))
  }

  return { connected, send }
}
