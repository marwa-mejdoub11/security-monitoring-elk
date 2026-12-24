import { useEffect, useState, type DragEvent, type FormEvent } from 'react'
import { apiRequest, uploadFile, type ApiFile, type FilesResponse, type Role } from './api'
import { errorText, formatDate, formatNumber, formatSize } from './format'

const MAX_SIZE = 100 * 1024 * 1024
const EXTENSIONS = ['csv', 'json', 'txt']

function UploadPage({ token, role }: { token: string; role: Role }) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string[]>([])
  const [dragging, setDragging] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [recent, setRecent] = useState<ApiFile[]>([])
  const [uploads, setUploads] = useState(0)
  const canUpload = role === 'admin' || role === 'analyste'
  const busy = progress !== null

  // Fichiers récents, actualisés toutes les 2 s tant qu'une indexation est en cours (1 min maximum)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    let ignore = false
    let attempts = 0
    function load() {
      apiRequest<FilesResponse>('/files?size=5', token)
        .then((data) => {
          if (ignore) return
          setRecent(data.files)
          if (data.files.some((item) => item.status === 'pending') && ++attempts < 30) timer = setTimeout(load, 2000)
        })
        .catch((loadError: unknown) => { if (!ignore) setError(errorText(loadError)) })
    }
    load()
    return () => {
      ignore = true
      clearTimeout(timer)
    }
  }, [token, uploads])

  async function choose(next: File | undefined) {
    if (!next || !canUpload || busy) return
    setMessage('')
    setError('')
    setFile(null)
    setPreview([])
    if (!EXTENSIONS.includes(next.name.split('.').pop()?.toLowerCase() ?? '')) {
      setError('Format non autorisé : choisissez un fichier CSV, JSON ou TXT.')
      return
    }
    if (next.size > MAX_SIZE) {
      setError(`Fichier trop volumineux (${formatSize(next.size)}). Maximum : 100 Mo.`)
      return
    }
    if (!next.size) {
      setError('Le fichier est vide.')
      return
    }
    // Le début du fichier suffit pour afficher les 10 premières lignes
    const start = await next.slice(0, 64 * 1024).text()
    setPreview(start.split(/\r?\n/).filter((line) => line.trim()).slice(0, 10))
    setFile(next)
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    if (event.dataTransfer.files.length > 1) {
      setError('Déposez un seul fichier à la fois.')
      return
    }
    void choose(event.dataTransfer.files[0])
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    setMessage('')
    setError('')
    setProgress(0)
    try {
      const response = await uploadFile<{ filename: string; total_logs: number }>(file, token, setProgress)
      setMessage(`${file.name} envoyé · ${formatNumber(response.total_logs)} log(s) en cours d’indexation.`)
      setFile(null)
      setPreview([])
      setUploads((count) => count + 1)
    } catch (uploadError) {
      setError(errorText(uploadError))
    } finally {
      setProgress(null)
    }
  }

  return (
    <>
      <section className="page-intro"><p className="eyebrow">INGESTION</p><h1>Importer des logs</h1><p className="muted">Déposez un fichier pour l’ajouter au pipeline d’analyse.</p></section>
      <section className="upload-layout">
        <form className="panel upload-panel" onSubmit={(event) => void submit(event)}>
          <label
            className={`drop-zone${file ? ' has-file' : ''}${dragging ? ' dragging' : ''}`}
            onDragLeave={() => setDragging(false)}
            onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
            onDrop={drop}
          >
            <span className="drop-icon">↑</span>
            <strong>{file ? file.name : 'Glissez un fichier ici ou cliquez pour le choisir'}</strong>
            <span>{file ? formatSize(file.size) : 'Formats acceptés : CSV, JSON ou TXT · 100 Mo maximum'}</span>
            <input accept=".csv,.json,.txt" disabled={!canUpload || busy} onChange={(event) => {
              void choose(event.target.files?.[0])
              event.target.value = '' // permet de choisir de nouveau le même fichier
            }} type="file" />
          </label>
          {preview.length > 0 && (
            <div className="file-preview">
              <h2>Aperçu ({preview.length} première{preview.length > 1 ? 's' : ''} ligne{preview.length > 1 ? 's' : ''})</h2>
              <pre>{preview.join('\n')}</pre>
            </div>
          )}
          {busy && (
            <div className="upload-progress">
              <progress aria-label="Progression de l’envoi" max={100} value={progress} />
              <span>{progress < 100 ? `${progress} %` : 'Vérification du fichier…'}</span>
            </div>
          )}
          {!canUpload && <p className="form-error">Votre rôle « lecteur » ne permet pas l’import. Connectez-vous avec un rôle analyste ou admin.</p>}
          {message && <p className="form-success" role="status">{message}</p>}
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full-width" disabled={!canUpload || !file || busy} type="submit">{busy ? 'Envoi en cours…' : 'Envoyer le fichier'}</button>
        </form>
        <aside className="panel upload-help">
          <h2>Avant l’import</h2>
          <ul>
            <li>Le fichier doit être encodé en UTF-8.</li>
            <li>Les CSV doivent contenir les colonnes <code>@timestamp</code>, <code>source_ip</code> et <code>status</code>, dans n’importe quel ordre.</li>
            <li>JSON : un événement par ligne ou un tableau, avec ces champs obligatoires.</li>
            <li>TXT, une ligne par événement : <code>date_ISO IP failed|success utilisateur message</code>.</li>
            <li>Chaque ligne est vérifiée. Une erreur indique le numéro de la ligne à corriger.</li>
          </ul>
        </aside>
      </section>
      <section className="panel recent-files">
        <h2>Imports récents</h2>
        {recent.length ? recent.map((item) => (
          <div className="recent-file" key={item.id}>
            <span className="filename-cell">{item.filename}</span>
            <span className="muted">{formatDate(item.upload_date)}</span>
            <span>{formatNumber(item.indexed_logs)} / {formatNumber(item.total_logs)} logs</span>
            <span className={`status-pill ${item.status === 'indexed' ? 'success' : ''}`}>{item.status === 'indexed' ? 'Indexé' : 'En attente'}</span>
          </div>
        )) : <p className="muted">Aucun fichier importé pour le moment.</p>}
      </section>
    </>
  )
}

export default UploadPage
