// HSTS only on HTTPS responses: browsers ignore it over plain HTTP, and sending it from
// http://localhost during development would be misleading.
export default defineEventHandler((event) => {
  const socket = event.node.req.socket as { encrypted?: boolean }
  if (socket.encrypted) {
    setResponseHeader(event, 'Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
  }
})
