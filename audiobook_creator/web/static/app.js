const state = {
  books: [],
  book: null,
  selectedChapterId: null,
  dirty: false,
  analysis: null,
  currentJobId: null,
  pollTimer: null,
  voiceCatalog: null,
  voicePageToken: "",
  voicePageStack: [],
  view: "projects",
  studioMode: "input",
  autosaveTimer: null,
  autosaving: false,
  saveError: "",
  generationConfirmResolve: null,
};

const GENERATION_MODEL_ID = "eleven_v3";
const DEFAULT_DELIVERY_PROFILE = "expressive";
const AUTOSAVE_DELAY_MS = 1400;

const els = {};

document.addEventListener("DOMContentLoaded", () => {
  removeUnsupportedMasteringUi();
  bindElements();
  bindEvents();
  showView("projects");
  setStudioMode("input");
  loadBooks();
  refreshVoiceResults();
});

function bindElements() {
  for (const id of [
    "statusText",
    "navProjectsButton",
    "navStudioButton",
    "settingsButton",
    "studioInputButton",
    "studioReviewButton",
    "projectsView",
    "studioView",
    "settingsView",
    "settingsForm",
    "elevenlabsApiKeyInput",
    "openaiApiKeyInput",
    "openaiModelInput",
    "openaiReasoningInput",
    "openaiTimeoutInput",
    "elevenlabsKeyStatus",
    "openaiKeyStatus",
    "settingsStatus",
    "saveSettingsButton",
    "testElevenLabsButton",
    "testOpenAiButton",
    "projectDataPath",
    "exportBookButton",
    "backupProjectsButton",
    "generationModal",
    "generationSummary",
    "generationWarnings",
    "cancelGenerationButton",
    "confirmGenerationButton",
    "currentBookTitle",
    "currentBookMeta",
    "activeChapterLabel",
    "refreshBooksButton",
    "newBookButton",
    "booksList",
    "newChapterButton",
    "renameBookButton",
    "deleteBookButton",
    "chaptersList",
    "chapterTitleInput",
    "saveChapterButton",
    "analyzeButton",
    "generateButton",
    "deleteChapterButton",
    "dirtyBadge",
    "editorStats",
    "detectedCharacters",
    "lineNumbers",
    "chapterEditor",
    "analysisOutput",
    "jobOutput",
    "aiProcessButton",
    "aiStatusText",
    "castWorkflowStatus",
    "checkWorkflowStatus",
    "charactersList",
    "addCharacterButton",
    "exportVoicesButton",
    "voiceCharacterSelect",
    "voiceSourceSelect",
    "voiceSearchInput",
    "voiceSearchButton",
    "voiceCatalogInfo",
    "voicePrevButton",
    "voiceNextButton",
    "voiceResults",
    "audioHistory",
  ]) {
    els[id] = document.getElementById(id);
  }
}

function bindEvents() {
  els.refreshBooksButton.addEventListener("click", loadBooks);
  if (els.newBookButton) els.newBookButton.addEventListener("click", createBook);
  els.navProjectsButton.addEventListener("click", () => showView("projects"));
  els.navStudioButton.addEventListener("click", () => enterStudio("review"));
  els.settingsButton.addEventListener("click", () => {
    showView("settings");
    loadSettings();
  });
  els.studioInputButton.addEventListener("click", () => {
    enterStudio("input");
  });
  els.studioReviewButton.addEventListener("click", () => {
    enterStudio("review");
  });
  els.settingsForm.addEventListener("submit", (event) => {
    event.preventDefault();
    saveSettings();
  });
  els.testElevenLabsButton.addEventListener("click", () => testConnection("elevenlabs"));
  els.testOpenAiButton.addEventListener("click", () => testConnection("openai"));
  els.exportBookButton.addEventListener("click", exportCurrentBook);
  els.backupProjectsButton.addEventListener("click", backupProjects);
  els.cancelGenerationButton.addEventListener("click", () => resolveGenerationConfirmation(false));
  els.confirmGenerationButton.addEventListener("click", () => resolveGenerationConfirmation(true));
  els.generationModal.addEventListener("click", (event) => {
    if (event.target === els.generationModal) resolveGenerationConfirmation(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !els.generationModal.hidden) {
      resolveGenerationConfirmation(false);
    }
  });
  document.querySelectorAll("[data-go-view]").forEach((button) => {
    button.addEventListener("click", () => {
      showView(button.dataset.goView || "projects");
      if (button.dataset.studioMode) setStudioMode(button.dataset.studioMode);
    });
  });
  document.querySelectorAll("[data-mode-target]").forEach((button) => {
    button.addEventListener("click", () => enterStudio(button.dataset.modeTarget || "review"));
  });
  els.renameBookButton.addEventListener("click", renameBook);
  els.deleteBookButton.addEventListener("click", deleteBook);
  els.newChapterButton.addEventListener("click", createChapter);
  els.saveChapterButton.addEventListener("click", saveChapter);
  els.analyzeButton.addEventListener("click", analyzeChapter);
  els.generateButton.addEventListener("click", generateChapter);
  els.deleteChapterButton.addEventListener("click", deleteChapter);
  els.aiProcessButton.addEventListener("click", processWithAi);
  els.addCharacterButton.addEventListener("click", addCharacter);
  els.exportVoicesButton.addEventListener("click", exportVoicesJson);
  els.voiceSearchButton.addEventListener("click", startVoiceSearch);
  els.voiceSourceSelect.addEventListener("change", startVoiceSearch);
  els.voicePrevButton.addEventListener("click", previousVoicePage);
  els.voiceNextButton.addEventListener("click", nextVoicePage);
  els.voiceSearchInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") startVoiceSearch();
  });
  els.chapterTitleInput.addEventListener("input", markDirty);
  els.chapterEditor.addEventListener("input", () => {
    markDirty();
    updateEditorStats();
    renderCharacters();
    renderWorkflowStatus();
  });
  els.chapterEditor.addEventListener("scroll", () => {
    els.lineNumbers.scrollTop = els.chapterEditor.scrollTop;
  });
}

function showView(view) {
  state.view = ["projects", "studio", "settings"].includes(view) ? view : "projects";
  document.body.dataset.view = state.view;
  for (const [name, element] of [
    ["projects", els.projectsView],
    ["studio", els.studioView],
    ["settings", els.settingsView],
  ]) {
    element.classList.toggle("active", state.view === name);
  }
  for (const [name, button] of [
    ["projects", els.navProjectsButton],
    ["studio", els.navStudioButton],
  ]) {
    button.classList.toggle("active", state.view === name);
  }
}

async function enterStudio(mode = "review") {
  await ensureSelectedBookHasChapter();
  showView("studio");
  setStudioMode(mode);
}

function setStudioMode(mode) {
  state.studioMode = mode === "review" ? "review" : "input";
  els.studioView.classList.toggle("mode-input", state.studioMode === "input");
  els.studioView.classList.toggle("mode-review", state.studioMode === "review");
  document.querySelectorAll("[data-mode-target]").forEach((button) => {
    button.classList.toggle("active", button.dataset.modeTarget === state.studioMode);
  });
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return data;
}

async function loadSettings() {
  els.settingsStatus.textContent = "Loading settings";
  try {
    const data = await api("/api/settings");
    const settings = data.settings || {};
    els.elevenlabsApiKeyInput.value = "";
    els.openaiApiKeyInput.value = "";
    els.elevenlabsApiKeyInput.placeholder = settings.elevenlabs_api_key_configured
      ? "Configured - paste a new key to replace"
      : "Paste ElevenLabs API key";
    els.openaiApiKeyInput.placeholder = settings.openai_api_key_configured
      ? "Configured - paste a new key to replace"
      : "Paste OpenAI API key";
    els.elevenlabsKeyStatus.textContent = settings.elevenlabs_api_key_configured
      ? "ElevenLabs key is configured"
      : "ElevenLabs key is missing";
    els.openaiKeyStatus.textContent = settings.openai_api_key_configured
      ? "OpenAI key is configured"
      : "OpenAI key is missing";
    els.openaiModelInput.value = settings.openai_model || "";
    els.openaiReasoningInput.value = settings.openai_reasoning_effort || "";
    els.openaiTimeoutInput.value = settings.openai_timeout_seconds || "";
    els.projectDataPath.textContent = settings.data_dir || settings.project_root || "Unknown";
    els.settingsStatus.textContent = "Settings loaded";
    updateSettingsButtons();
  } catch (error) {
    els.settingsStatus.textContent = error.message;
  }
}

async function saveSettings() {
  els.saveSettingsButton.disabled = true;
  els.settingsStatus.textContent = "Saving settings";
  try {
    const data = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        elevenlabs_api_key: els.elevenlabsApiKeyInput.value,
        openai_api_key: els.openaiApiKeyInput.value,
        openai_model: els.openaiModelInput.value,
        openai_reasoning_effort: els.openaiReasoningInput.value,
        openai_timeout_seconds: els.openaiTimeoutInput.value,
      }),
    });
    els.settingsStatus.textContent = "Settings saved";
    const settings = data.settings || {};
    els.elevenlabsApiKeyInput.value = "";
    els.openaiApiKeyInput.value = "";
    els.elevenlabsApiKeyInput.placeholder = settings.elevenlabs_api_key_configured
      ? "Configured - paste a new key to replace"
      : "Paste ElevenLabs API key";
    els.openaiApiKeyInput.placeholder = settings.openai_api_key_configured
      ? "Configured - paste a new key to replace"
      : "Paste OpenAI API key";
    els.elevenlabsKeyStatus.textContent = settings.elevenlabs_api_key_configured
      ? "ElevenLabs key is configured"
      : "ElevenLabs key is missing";
    els.openaiKeyStatus.textContent = settings.openai_api_key_configured
      ? "OpenAI key is configured"
      : "OpenAI key is missing";
    els.projectDataPath.textContent = settings.data_dir || settings.project_root || "Unknown";
    updateSettingsButtons();
  } catch (error) {
    els.settingsStatus.textContent = error.message;
  } finally {
    els.saveSettingsButton.disabled = false;
  }
}

async function testConnection(provider) {
  const statusElement = provider === "openai" ? els.openaiKeyStatus : els.elevenlabsKeyStatus;
  const button = provider === "openai" ? els.testOpenAiButton : els.testElevenLabsButton;
  statusElement.textContent = "Testing connection...";
  button.disabled = true;
  try {
    const data = await api("/api/settings/check", {
      method: "POST",
      body: JSON.stringify({ provider }),
    });
    const result = data.check || {};
    statusElement.textContent = result.message || (result.ok ? "Connection works" : "Connection failed");
    statusElement.className = result.warning ? "status-warn" : result.ok ? "status-ok" : "status-error";
    els.settingsStatus.textContent = statusElement.textContent;
  } catch (error) {
    statusElement.textContent = error.message;
    statusElement.className = "status-error";
    els.settingsStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function updateSettingsButtons() {
  els.exportBookButton.disabled = !state.book;
}

function exportCurrentBook() {
  if (!state.book) {
    els.settingsStatus.textContent = "Open a book before exporting it.";
    return;
  }
  downloadUrl(`/api/books/${state.book.id}/export`);
  els.settingsStatus.textContent = `Exporting ${state.book.title || "current book"}`;
}

function backupProjects() {
  downloadUrl("/api/backup");
  els.settingsStatus.textContent = "Creating project backup";
}

function downloadUrl(url) {
  const link = document.createElement("a");
  link.href = url;
  link.download = "";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

async function loadBooks() {
  setStatus("Loading books");
  try {
    const data = await api("/api/books");
    state.books = data.books || [];
    renderBooks();
    if (!state.book && state.books.length > 0) {
      await loadBook(state.books[0].id);
    } else if (state.book) {
      const stillExists = state.books.some((book) => book.id === state.book.id);
      if (!stillExists) clearWorkspace();
    }
    setStatus("Ready");
  } catch (error) {
    setStatus(error.message);
  }
}

async function loadBook(bookId, preferredChapterId = null) {
  setStatus("Opening book");
  const data = await api(`/api/books/${bookId}`);
  state.book = data.book;
  const preferredChapter = preferredChapterId
    ? state.book.chapters.find((chapter) => chapter.id === preferredChapterId)
    : null;
  state.selectedChapterId = preferredChapter?.id || state.book.chapters[0]?.id || null;
  state.dirty = false;
  state.analysis = null;
  renderAll();
  setStatus("Ready");
}

async function ensureSelectedBookHasChapter() {
  if (!state.book && state.books.length) {
    await loadBook(state.books[0].id);
  }
  if (!state.book || state.book.chapters.length) return;
  setStatus("Creating first chapter");
  const data = await api(`/api/books/${state.book.id}/chapters`, {
    method: "POST",
    body: JSON.stringify({ title: "Chapter 1", text: "" }),
  });
  state.book = data.book;
  state.selectedChapterId = data.chapter.id;
  state.dirty = false;
  state.analysis = null;
  renderAll();
  setStatus("Chapter ready");
}

async function createBook() {
  const title = prompt("Book title", "Untitled Book");
  if (title === null) return;
  const data = await api("/api/books", {
    method: "POST",
    body: JSON.stringify({ title }),
  });
  state.book = data.book;
  state.selectedChapterId = null;
  await loadBooks();
  await loadBook(data.book.id);
  showView("projects");
}

async function renameBook() {
  if (!state.book) return;
  const title = prompt("Book title", state.book.title);
  if (title === null) return;
  const data = await api(`/api/books/${state.book.id}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
  state.book = data.book;
  await loadBooks();
  renderAll();
}

async function deleteBook() {
  if (!state.book) return;
  if (!confirm(`Delete "${state.book.title}"?`)) return;
  await api(`/api/books/${state.book.id}`, { method: "DELETE" });
  clearWorkspace();
  showView("projects");
  await loadBooks();
}

async function createChapter() {
  if (!state.book) return;
  const title = prompt("Chapter title", `Chapter ${state.book.chapters.length + 1}`);
  if (title === null) return;
  const data = await api(`/api/books/${state.book.id}/chapters`, {
    method: "POST",
    body: JSON.stringify({ title, text: "[Narrator] " }),
  });
  state.book = data.book;
  state.selectedChapterId = data.chapter.id;
  state.dirty = false;
  state.analysis = null;
  renderAll();
  showView("studio");
  setStudioMode("input");
}

async function saveChapter(options = {}) {
  clearScheduledAutosave();
  const chapter = selectedChapter();
  if (!state.book || !chapter) return;
  const bookId = state.book.id;
  const chapterId = chapter.id;
  state.autosaving = true;
  state.saveError = "";
  updateDirtyBadge();
  try {
    const data = await api(`/api/books/${bookId}/chapters/${chapterId}`, {
      method: "PATCH",
      body: JSON.stringify({
        title: els.chapterTitleInput.value,
        text: els.chapterEditor.value,
      }),
    });
    state.book = data.book;
    state.selectedChapterId = data.chapter.id;
    state.dirty = false;
    state.analysis = null;
    clearLocalDraft(bookId, chapterId);
    if (options.refresh === false) {
      renderProjectSummary();
      renderChapters();
      renderCharacters();
      renderAudioHistory();
      renderWorkflowStatus();
      updateButtons();
      updateDirtyBadge();
    } else {
      renderAll();
    }
    setStatus(options.silent ? "Autosaved" : "Saved");
    return data.chapter;
  } catch (error) {
    state.saveError = error.message;
    setStatus(error.message);
    updateDirtyBadge();
    throw error;
  } finally {
    state.autosaving = false;
    updateDirtyBadge();
  }
}

async function deleteChapter() {
  const chapter = selectedChapter();
  if (!state.book || !chapter) return;
  if (!confirm(`Delete "${chapter.title}"?`)) return;
  clearLocalDraft(state.book.id, chapter.id);
  const data = await api(`/api/books/${state.book.id}/chapters/${chapter.id}`, {
    method: "DELETE",
  });
  state.book = data.book;
  state.selectedChapterId = state.book.chapters[0]?.id || null;
  state.dirty = false;
  state.analysis = null;
  renderAll();
}

async function analyzeChapter() {
  const chapter = await saveIfDirty();
  if (!state.book || !chapter) return;
  setStatus("Analyzing chapter");
  const data = await api(`/api/books/${state.book.id}/chapters/${chapter.id}/analyze`, {
    method: "POST",
    body: JSON.stringify({ max_chars: 1800, model_id: GENERATION_MODEL_ID }),
  });
  state.analysis = data.analysis;
  renderAnalysis();
  setStatus(data.analysis.message);
}

async function generateChapter() {
  const chapter = await saveIfDirty();
  if (!state.book || !chapter) return;
  await analyzeChapter();
  if (!state.analysis || state.analysis.status !== "ok") return;
  if (!(await confirmGenerationCost(state.analysis.cost_estimate))) return;
  const data = await api(`/api/books/${state.book.id}/chapters/${chapter.id}/generate`, {
    method: "POST",
    body: JSON.stringify({
      max_chars: 1800,
      model_id: GENERATION_MODEL_ID,
      delivery_profile: DEFAULT_DELIVERY_PROFILE,
    }),
  });
  state.currentJobId = data.job.id;
  renderJob(data.job);
  pollJob(data.job.id);
}

async function processWithAi() {
  const chapter = await saveIfDirty();
  if (!state.book || !chapter) return;
  setAiStatus("Processing...");
  setStatus("Processing text");
  els.aiProcessButton.disabled = true;
  try {
    const data = await api(`/api/books/${state.book.id}/chapters/${chapter.id}/ai-process`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    state.book = data.book;
    state.selectedChapterId = data.chapter?.id || chapter.id;
    state.dirty = false;
    state.analysis = null;
    renderAll();
    const warningCount = data.warnings?.length || 0;
    setAiStatus(warningCount ? `Text ready, ${warningCount} warnings` : "Text ready");
    setStatus("Text ready");
    setStudioMode("review");
  } catch (error) {
    setAiStatus(error.message);
    setStatus(error.message);
  } finally {
    updateButtons();
  }
}

function exportVoicesJson() {
  if (!state.book) return;
  const entries = (state.book.characters || []).map((character) => ({
    name: character.name,
    voice: character.voice || "",
    id: character.id || "",
  }));
  const blob = new Blob([JSON.stringify(entries, null, 2) + "\n"], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "chapter_voices.json";
  link.click();
  URL.revokeObjectURL(url);
}

async function updateCharacter(name, voice, id, metadata = {}) {
  if (!state.book) return;
  const data = await api(`/api/books/${state.book.id}/characters`, {
    method: "POST",
    body: JSON.stringify({ name, voice, id, ...metadata }),
  });
  state.book = data.book;
  renderCharacters();
  setStatus(`Updated ${name}`);
}

async function addCharacter() {
  if (!state.book) return;
  const name = prompt("Character name", "");
  if (name === null) return;
  const cleanName = normalizeCharacterName(name);
  if (!cleanName) return;
  const data = await api(`/api/books/${state.book.id}/characters`, {
    method: "POST",
    body: JSON.stringify({ name: cleanName, voice: "", id: "" }),
  });
  state.book = data.book;
  renderCharacters();
  setStatus(`Added ${cleanName}`);
}

async function renameCharacter(sourceName, targetName) {
  if (!state.book) return;
  const source = normalizeCharacterName(sourceName);
  const target = normalizeCharacterName(targetName);
  if (!source || !target || source === target) return;
  const existing = getCharacterRows().some((character) => character.name === target);
  if (existing && !confirm(`Merge "${source}" into "${target}"?`)) return;
  await saveIfDirty();
  const data = await api(`/api/books/${state.book.id}/characters/merge`, {
    method: "POST",
    body: JSON.stringify({ source, target }),
  });
  state.book = data.book;
  state.selectedChapterId = selectedChapter()?.id || state.book.chapters[0]?.id || null;
  state.dirty = false;
  state.analysis = null;
  renderAll();
  setStatus(existing ? `Merged ${source} into ${target}` : `Renamed ${source} to ${target}`);
}

async function mergeCharacter(sourceName, targetName) {
  if (!state.book) return;
  const source = normalizeCharacterName(sourceName);
  const target = normalizeCharacterName(targetName);
  if (!source || !target || source === target) return;
  if (!confirm(`Merge "${source}" into "${target}" and rewrite matching speaker tags?`)) return;
  await saveIfDirty();
  const data = await api(`/api/books/${state.book.id}/characters/merge`, {
    method: "POST",
    body: JSON.stringify({ source, target }),
  });
  state.book = data.book;
  state.selectedChapterId = selectedChapter()?.id || state.book.chapters[0]?.id || null;
  state.dirty = false;
  state.analysis = null;
  renderAll();
  setStatus(`Merged ${source} into ${target}`);
}

async function deleteCharacter(name, present) {
  if (!state.book) return;
  const cleanName = normalizeCharacterName(name);
  if (!cleanName) return;
  const note = present ? " It is still tagged in this chapter, so it will remain visible as a detected speaker." : "";
  if (!confirm(`Remove "${cleanName}" from the book cast?${note}`)) return;
  const data = await api(`/api/books/${state.book.id}/characters/delete`, {
    method: "POST",
    body: JSON.stringify({ name: cleanName }),
  });
  state.book = data.book;
  renderCharacters();
  setStatus(`Removed ${cleanName}`);
}

function startVoiceSearch() {
  state.voicePageToken = "";
  state.voicePageStack = [];
  refreshVoiceResults();
}

async function nextVoicePage() {
  const nextToken = state.voiceCatalog?.next_page_token || "";
  if (!nextToken) return;
  state.voicePageStack.push(state.voicePageToken);
  state.voicePageToken = nextToken;
  await refreshVoiceResults();
}

async function previousVoicePage() {
  if (!state.voicePageStack.length) return;
  state.voicePageToken = state.voicePageStack.pop() || "";
  await refreshVoiceResults();
}

async function refreshVoiceResults() {
  const query = encodeURIComponent(els.voiceSearchInput?.value || "");
  const source = encodeURIComponent(els.voiceSourceSelect?.value || "library");
  const pageToken = state.voicePageToken
    ? `&page_token=${encodeURIComponent(state.voicePageToken)}`
    : "";
  const data = await api(`/api/voices?q=${query}&source=${source}&limit=80${pageToken}`);
  state.voiceCatalog = data.catalog || null;
  renderVoiceCatalogInfo();
  renderVoiceResults(data.voices || []);
}

async function assignVoice(voice) {
  const characterName = els.voiceCharacterSelect.value;
  if (!characterName) return;
  await updateCharacter(characterName, voice.voice || voice.name, voice.id, {
    rate: voice.rate,
    fiat_rate: voice.fiat_rate,
    source: state.voiceCatalog?.source || "",
    category: voice.category || "",
    preview_url: voice.preview_url || "",
  });
}

function pollJob(jobId) {
  clearInterval(state.pollTimer);
  state.pollTimer = setInterval(async () => {
    try {
      const data = await api(`/api/jobs/${jobId}`);
      renderJob(data.job);
      if (["completed", "failed"].includes(data.job.status)) {
        clearInterval(state.pollTimer);
        await loadBook(state.book.id, state.selectedChapterId);
      }
    } catch (error) {
      clearInterval(state.pollTimer);
      setStatus(error.message);
    }
  }, 1800);
}

async function saveIfDirty() {
  if (state.dirty) {
    await saveChapter();
  }
  return selectedChapter();
}

function renderAll() {
  renderProjectSummary();
  renderBooks();
  renderChapters();
  renderEditor();
  renderCharacters();
  renderAnalysis();
  renderAudioHistory();
  renderWorkflowStatus();
  updateButtons();
  updateSettingsButtons();
}

function renderProjectSummary() {
  const chapterCount = state.book?.chapters?.length || 0;
  const characterCount = state.book?.characters?.length || 0;
  if (els.currentBookTitle) {
    els.currentBookTitle.textContent = state.book?.title || "Open a project";
  }
  if (els.currentBookMeta) {
    els.currentBookMeta.textContent = state.book
      ? `${chapterCount} chapters - ${characterCount} characters`
      : "Production";
  }
  if (els.activeChapterLabel) {
    els.activeChapterLabel.textContent = selectedChapter() ? "AI tagging complete" : "No chapter selected";
  }
}

function renderBooks() {
  els.booksList.innerHTML = "";
  if (!state.books.length) {
    const empty = document.createElement("button");
    empty.type = "button";
    empty.className = "create-project-card";
    empty.innerHTML = `
      <span class="material-symbols-outlined" aria-hidden="true">add_circle</span>
      <span>Create New Project</span>
    `;
    empty.addEventListener("click", createBook);
    els.booksList.appendChild(empty);
    return;
  }
  const books = [...state.books].sort((a, b) => {
    const aCreated = a.created_at || a.updated_at || "";
    const bCreated = b.created_at || b.updated_at || "";
    return aCreated.localeCompare(bCreated);
  });
  for (const book of books) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `project-card ${state.book?.id === book.id ? "active" : ""}`;
    const chapterCount = Number(book.chapter_count || 0);
    const characterCount = Number(book.character_count || 0);
    const progress = Math.max(8, Math.min(100, chapterCount ? chapterCount * 12 : 8));
    button.innerHTML = `
      <span class="project-card-top">
        <span class="book-cover"><span class="material-symbols-outlined" aria-hidden="true">menu_book</span></span>
      </span>
      <span>
        <h4>${escapeHtml(book.title)}</h4>
        <p>${chapterCount} chapters, ${characterCount} characters</p>
      </span>
      <span>
        <span class="progress-row"><span>Progress</span><strong>${chapterCount} chapters</strong></span>
        <span class="progress-track"><span style="width: ${progress}%"></span></span>
      </span>
      <span class="project-stats">
        <span><span>Chapters</span><strong>${chapterCount}</strong></span>
        <span><span>Characters</span><strong>${characterCount}</strong></span>
      </span>
    `;
    button.addEventListener("click", async () => {
      await loadBook(book.id);
      await enterStudio("input");
    });
    els.booksList.appendChild(button);
  }
  const createButton = document.createElement("button");
  createButton.type = "button";
  createButton.className = "create-project-card";
  createButton.innerHTML = `
    <span class="material-symbols-outlined" aria-hidden="true">add_circle</span>
    <span>Create New Project</span>
  `;
  createButton.addEventListener("click", createBook);
  els.booksList.appendChild(createButton);
}

function renderChapters() {
  els.chaptersList.innerHTML = "";
  if (!state.book) {
    els.chaptersList.innerHTML = `<div class="empty-state">Create or open a book.</div>`;
    return;
  }
  if (!state.book.chapters.length) {
    els.chaptersList.innerHTML = `<div class="empty-state">No chapters yet.</div>`;
    return;
  }
  for (const chapter of state.book.chapters) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `list-item ${state.selectedChapterId === chapter.id ? "active" : ""}`;
    button.innerHTML = `
      <span class="material-symbols-outlined list-icon" aria-hidden="true">list_alt</span>
      <span class="item-copy">
        <span class="item-title">${escapeHtml(chapter.title)}</span>
        <span class="item-subtitle">${lineCount(chapter.text)} lines</span>
      </span>
    `;
    button.addEventListener("click", async () => {
      if (state.dirty) {
        try {
          await saveChapter({ silent: true, refresh: false });
        } catch {
          return;
        }
      }
      state.selectedChapterId = chapter.id;
      state.dirty = false;
      state.saveError = "";
      state.analysis = null;
      renderAll();
      showView("studio");
      setStudioMode("review");
    });
    els.chaptersList.appendChild(button);
  }
}

function renderEditor() {
  const chapter = selectedChapter();
  const draft = state.book && chapter ? loadLocalDraft(state.book.id, chapter) : null;
  els.chapterTitleInput.value = draft?.title ?? chapter?.title ?? "";
  els.chapterEditor.value = draft?.text ?? chapter?.text ?? "";
  if (draft) {
    state.dirty = true;
    state.saveError = "";
    setStatus("Recovered unsaved local draft");
  }
  updateEditorStats();
  updateDirtyBadge();
}

function renderCharacters() {
  const characters = getCharacterRows();
  els.charactersList.innerHTML = "";
  els.voiceCharacterSelect.innerHTML = "";

  if (!characters.length) {
    els.charactersList.innerHTML = `<div class="empty-state">No characters yet.</div>`;
  }

  for (const character of characters) {
    const option = document.createElement("option");
    option.value = character.name;
    option.textContent = character.name;
    els.voiceCharacterSelect.appendChild(option);

    const row = document.createElement("div");
    row.className = [
      "character-row",
      character.present ? "present" : "absent",
      character.saved ? "saved" : "detected-only",
      !character.id ? "missing" : "",
    ].filter(Boolean).join(" ");
    const mergeOptions = characters
      .filter((item) => item.name !== character.name)
      .map((item) => `<option value="${escapeAttr(item.name)}">${escapeHtml(item.name)}</option>`)
      .join("");
    row.innerHTML = `
      <div class="character-heading">
        <input data-field="name" class="character-name-input" value="${escapeAttr(character.name)}">
        <div class="character-badges">
          <span class="presence-badge ${character.present ? "present" : "absent"}">${character.present ? "In chapter" : "Not in chapter"}</span>
          ${renderRateBadge(character)}
        </div>
      </div>
      <div class="field-grid">
        <label>Voice name <input data-field="voice" value="${escapeAttr(character.voice || "")}"></label>
        <label>Voice ID <input data-field="id" value="${escapeAttr(character.id || "")}"></label>
      </div>
      <div class="character-actions">
        <button type="button" data-action="rename">Rename</button>
        <button type="button" data-action="remove" class="danger" ${character.saved ? "" : "disabled"}>Remove</button>
      </div>
      <div class="merge-row">
        <select data-field="merge-target" ${mergeOptions ? "" : "disabled"}>
          <option value="">Merge into...</option>
          ${mergeOptions}
        </select>
        <button type="button" data-action="merge" ${mergeOptions ? "" : "disabled"}>Merge</button>
      </div>
    `;
    const saveCharacterEdit = debounce(() => {
      updateCharacter(
        character.name,
        row.querySelector("[data-field='voice']").value,
        row.querySelector("[data-field='id']").value,
      );
    }, 450);
    row.querySelector("[data-field='voice']").addEventListener("input", saveCharacterEdit);
    row.querySelector("[data-field='id']").addEventListener("input", saveCharacterEdit);
    row.querySelector("[data-field='voice']").addEventListener("change", saveCharacterEdit.flush);
    row.querySelector("[data-field='id']").addEventListener("change", saveCharacterEdit.flush);
    row.querySelector("[data-action='rename']").addEventListener("click", () => {
      renameCharacter(character.name, row.querySelector("[data-field='name']").value);
    });
    row.querySelector("[data-action='merge']").addEventListener("click", () => {
      mergeCharacter(character.name, row.querySelector("[data-field='merge-target']").value);
    });
    row.querySelector("[data-action='remove']").addEventListener("click", () => {
      deleteCharacter(character.name, character.present);
    });
    els.charactersList.appendChild(row);
  }
}

function getCharacterRows() {
  const detected = detectCharacters(els.chapterEditor.value);
  const detectedOrder = new Map(detected.map((name, index) => [name, index]));
  const byName = new Map();

  for (const character of state.book?.characters || []) {
    const name = normalizeCharacterName(character.name);
    if (!name) continue;
    byName.set(name, {
      ...character,
      name,
      saved: true,
      present: detectedOrder.has(name),
      order: detectedOrder.has(name) ? detectedOrder.get(name) : Number.MAX_SAFE_INTEGER,
    });
  }

  for (const name of detected) {
    if (byName.has(name)) continue;
    byName.set(name, {
      name,
      voice: "",
      id: "",
      notes: "",
      saved: false,
      present: true,
      order: detectedOrder.get(name),
    });
  }

  return Array.from(byName.values()).sort((a, b) => {
    if (a.present !== b.present) return a.present ? -1 : 1;
    if (a.present && b.present) return a.order - b.order;
    return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
  });
}

function renderVoiceResults(voices) {
  els.voiceResults.innerHTML = "";
  if (!voices.length) {
    els.voiceResults.innerHTML = `<div class="empty-state">No voices found.</div>`;
    return;
  }
  for (const voice of voices) {
    const row = document.createElement("div");
    row.className = "voice-row";
    row.innerHTML = `
      <div class="voice-title">${escapeHtml(voice.voice || voice.name || voice.id)}</div>
      <p>${escapeHtml([voice.gender, voice.age, voice.accent, voice.category].filter(Boolean).join(" - "))}</p>
      <p>${escapeHtml(displayTextTerminology(voice.description || voice.id))}</p>
      <div class="voice-actions">
        <button type="button" data-action="assign">Assign</button>
        ${voice.preview_url ? `<a href="${escapeAttr(voice.preview_url)}" target="_blank" rel="noreferrer"><button type="button">Preview</button></a>` : ""}
      </div>
      ${renderVoiceRateInfo(voice)}
    `;
    row.querySelector("[data-action='assign']").addEventListener("click", () => assignVoice(voice));
    els.voiceResults.appendChild(row);
  }
}

function renderRateBadge(character) {
  if (!character.saved || character.rate === null || character.rate === undefined || character.rate === "") {
    return `<span class="rate-badge unknown">Rate unknown</span>`;
  }
  const rate = Number(character.rate);
  if (!Number.isFinite(rate) || rate <= 0) return `<span class="rate-badge unknown">Rate unknown</span>`;
  const cssClass = rate > 1 ? "custom" : "standard";
  return `<span class="rate-badge ${cssClass}">${formatMultiplier(rate)} rate</span>`;
}

function renderVoiceRateInfo(voice) {
  const rate = Number(voice.rate);
  if (!Number.isFinite(rate) || rate <= 1) return "";
  const fiat = Number(voice.fiat_rate);
  const fiatText = Number.isFinite(fiat) ? `, about ${formatUsd(fiat)} / 1K` : "";
  return `<p class="rate-warning">Custom rate: ${formatMultiplier(rate)} credits${fiatText}</p>`;
}

function renderVoiceCatalogInfo() {
  const catalog = state.voiceCatalog;
  if (!catalog) {
    els.voiceCatalogInfo.textContent = "";
    els.voicePrevButton.disabled = true;
    els.voiceNextButton.disabled = true;
    return;
  }
  const sourceLabel = catalog.source.includes("v2") ? "ElevenLabs V2 live" : "ElevenLabs public English library";
  const endpoint = catalog.source_url ? ` from ${catalog.source_url}` : "";
  const total = catalog.total_available_voices ? `${catalog.total_available_voices} matches` : "available voices";
  const showing = `Showing ${catalog.result_count || 0} voices`;
  const search = catalog.search ? ` for "${catalog.search}"` : "";
  const page = Number.isInteger(catalog.page) ? ` Page ${catalog.page + 1}.` : "";
  const fallback = catalog.live_error ? ` Live search failed: ${catalog.live_error}` : "";
  els.voiceCatalogInfo.textContent =
    `${sourceLabel}: ${showing} of ${total}${search}${endpoint}.${page}${fallback}`;
  els.voicePrevButton.disabled = !state.voicePageStack.length;
  els.voiceNextButton.disabled = !catalog.next_page_token;
}

function renderCostEstimate(estimate) {
  if (!estimate) return "";
  const custom = estimate.custom_rate_speakers || [];
  const unknown = estimate.unknown_rate_speakers || [];
  const customText = custom.length
    ? `<br><span class="cost-warning">Custom-rate voices: ${escapeHtml(custom.map((item) => `${item.name} (${formatMultiplier(item.rate)})`).join(", "))}</span>`
    : "";
  const unknownText = unknown.length
    ? `<br><span class="cost-warning">Rate unknown for: ${escapeHtml(unknown.join(", "))}. Estimate assumes 1x.</span>`
    : "";
  return `
    <br><span class="cost-estimate">
      Estimated ElevenLabs API cost: ${formatUsd(estimate.estimated_usd)}
      (${formatUsd(estimate.price_per_1000_usd)} / 1K chars, ${escapeHtml(estimate.model_id || GENERATION_MODEL_ID)})
    </span>
    ${customText}
    ${unknownText}
  `;
}

function confirmGenerationCost(estimate) {
  const chapter = selectedChapter();
  if (!estimate) {
    return showGenerationConfirmation({
      summary: [
        ["Chapter", chapter?.title || "Current chapter"],
        ["Model", GENERATION_MODEL_ID],
        ["Delivery", "Expressive"],
      ],
      warnings: ["No cost estimate is available. Regenerating will charge again."],
    });
  }
  const warnings = [];
  if (estimate.custom_rate_speakers?.length) {
    warnings.push(`Custom-rate voices: ${estimate.custom_rate_speakers.map((item) => `${item.name} (${formatMultiplier(item.rate)})`).join(", ")}`);
  }
  if (estimate.unknown_rate_speakers?.length) {
    warnings.push(`Unknown rate voices, assumed 1x: ${estimate.unknown_rate_speakers.join(", ")}`);
  }
  warnings.push("Regenerating this chapter will charge again.");
  return showGenerationConfirmation({
    summary: [
      ["Chapter", chapter?.title || "Current chapter"],
      ["Characters", String(estimate.total_text_chars || 0)],
      ["Estimated price", formatUsd(estimate.estimated_usd)],
      ["Rate", `${formatUsd(estimate.price_per_1000_usd)} / 1K chars`],
      ["Model", estimate.model_id || GENERATION_MODEL_ID],
      ["Delivery", "Expressive"],
      ["Missing voices", state.analysis?.missing_voices?.length ? state.analysis.missing_voices.join(", ") : "None"],
    ],
    warnings,
  });
}

function showGenerationConfirmation({ summary, warnings }) {
  els.generationSummary.innerHTML = summary
    .map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`)
    .join("");
  els.generationWarnings.innerHTML = warnings
    .map((warning) => `<div class="modal-warning">${escapeHtml(warning)}</div>`)
    .join("");
  els.generationModal.hidden = false;
  els.confirmGenerationButton.focus();
  return new Promise((resolve) => {
    state.generationConfirmResolve = resolve;
  });
}

function resolveGenerationConfirmation(confirmed) {
  if (els.generationModal.hidden) return;
  els.generationModal.hidden = true;
  const resolve = state.generationConfirmResolve;
  state.generationConfirmResolve = null;
  if (resolve) resolve(Boolean(confirmed));
}

function renderAnalysis() {
  const analysis = state.analysis;
  if (!analysis) {
    els.analysisOutput.className = "analysis-output";
    els.analysisOutput.textContent = "No analysis yet.";
    renderWorkflowStatus();
    return;
  }
  const cssClass = analysis.status === "ok" ? "ok" : analysis.status === "missing_voices" ? "warn" : "error";
  els.analysisOutput.className = `analysis-output ${cssClass}`;
  const estimate = renderCostEstimate(analysis.cost_estimate);
  els.analysisOutput.innerHTML = `
    <strong>${escapeHtml(analysis.message)}</strong><br>
    ${analysis.line_count} lines, ${analysis.character_count} speakers, ${analysis.total_text_chars} text characters, ${analysis.chunk_count} chunks
    ${analysis.missing_voices?.length ? `<br>Missing: ${escapeHtml(analysis.missing_voices.join(", "))}` : ""}
    ${estimate}
  `;
  renderWorkflowStatus();
}

function renderJob(job) {
  if (!job) {
    els.jobOutput.innerHTML = "";
    return;
  }
  const progress = Number(job.progress || 0);
  els.jobOutput.innerHTML = `
    <strong>${escapeHtml(job.status)}</strong> ${progress}%<br>
    ${escapeHtml(job.message || "")}<br>
    <div class="audio-progress"><span style="width: ${Math.max(0, Math.min(progress, 100))}%"></span></div>
    ${job.audio_url ? `<audio controls src="${escapeAttr(job.audio_url)}"></audio>` : ""}
  `;
  setStatus(job.message || job.status);
  renderWorkflowStatus();
}

function renderWorkflowStatus() {
  if (!els.castWorkflowStatus || !els.checkWorkflowStatus) return;
  const chapter = selectedChapter();
  if (!state.book || !chapter) {
    els.castWorkflowStatus.textContent = "Open a chapter";
    els.checkWorkflowStatus.textContent = "Not checked";
    return;
  }

  const characters = getCharacterRows();
  const present = characters.filter((character) => character.present);
  const missing = present.filter((character) => !character.id);
  els.castWorkflowStatus.textContent = present.length
    ? missing.length
      ? `${present.length} speakers, ${missing.length} missing`
      : `${present.length} speakers ready`
    : "No speakers";

  if (!state.analysis) {
    els.checkWorkflowStatus.textContent = state.dirty ? "Save before check" : "Not checked";
  } else if (state.analysis.status === "ok") {
    const estimate = state.analysis.cost_estimate;
    els.checkWorkflowStatus.textContent = estimate
      ? `${formatUsd(estimate.estimated_usd)} estimate`
      : "Ready";
  } else {
    els.checkWorkflowStatus.textContent = state.analysis.message || "Needs attention";
  }

}

function renderAudioHistory() {
  const chapter = selectedChapter();
  const generations = (state.book?.generations || [])
    .filter((generation) => generation.chapter_id === chapter?.id)
    .slice()
    .reverse();
  els.audioHistory.innerHTML = "";
  if (!chapter) {
    els.audioHistory.innerHTML = `<div class="empty-state">Open a chapter.</div>`;
    return;
  }
  if (!generations.length) {
    els.audioHistory.innerHTML = `<div class="empty-state">No audio for this chapter yet.</div>`;
    return;
  }
  for (const generation of generations.slice(0, 8)) {
    const row = document.createElement("div");
    row.className = "audio-row";
    const progress = Number(generation.progress || 0);
    const canDownload = generation.status === "completed" && generation.audio_url;
    const canRetry = generation.status === "failed";
    row.innerHTML = `
      <div class="audio-status">
        <strong>${escapeHtml(chapter.title || "Untitled Chapter")}</strong>
        <span>${escapeHtml(generation.status || "queued")} ${progress}%</span>
      </div>
      <p>${escapeHtml(generation.message || generation.created_at || "")}</p>
      <div class="audio-progress"><span style="width: ${Math.max(0, Math.min(progress, 100))}%"></span></div>
      ${generation.error ? `<p class="audio-error">${escapeHtml(generation.error)}</p>` : ""}
      ${generation.audio_url ? `<audio controls src="${escapeAttr(generation.audio_url)}"></audio>` : ""}
      <div class="audio-actions">
        ${canDownload ? `<a href="${escapeAttr(generation.audio_url)}" download><button type="button"><span class="material-symbols-outlined" aria-hidden="true">download</span>Download</button></a>` : ""}
        ${canRetry ? `<button type="button" data-action="retry-generation"><span class="material-symbols-outlined" aria-hidden="true">refresh</span>Retry</button>` : ""}
      </div>
    `;
    const retryButton = row.querySelector("[data-action='retry-generation']");
    if (retryButton) retryButton.addEventListener("click", generateChapter);
    els.audioHistory.appendChild(row);
  }
}

function updateEditorStats() {
  const text = els.chapterEditor.value;
  const lines = Math.max(1, text.split("\n").length);
  els.lineNumbers.textContent = Array.from({ length: lines }, (_, index) => index + 1).join("\n");
  els.lineNumbers.scrollTop = els.chapterEditor.scrollTop;
  els.editorStats.textContent = `${lines} lines, ${text.length} characters`;
  const characters = detectCharacters(text);
  els.detectedCharacters.textContent = characters.length ? `${characters.length} speakers: ${characters.join(", ")}` : "No speakers";
}

function updateButtons() {
  const hasBook = Boolean(state.book);
  const hasChapter = Boolean(selectedChapter());
  for (const button of [
    els.newChapterButton,
    els.renameBookButton,
    els.exportBookButton,
    els.deleteBookButton,
    els.addCharacterButton,
    els.exportVoicesButton,
  ]) {
    button.disabled = !hasBook;
  }
  for (const button of [
    els.saveChapterButton,
    els.analyzeButton,
    els.generateButton,
    els.deleteChapterButton,
    els.aiProcessButton,
  ]) {
    button.disabled = !hasChapter;
  }
  els.chapterTitleInput.disabled = !hasChapter;
  els.chapterEditor.disabled = !hasChapter;
}

function markDirty() {
  state.dirty = true;
  state.saveError = "";
  persistLocalDraft();
  scheduleAutosave();
  updateDirtyBadge();
}

function updateDirtyBadge() {
  if (state.saveError) {
    els.dirtyBadge.textContent = "Save failed";
    els.dirtyBadge.className = "badge error";
    return;
  }
  if (state.autosaving) {
    els.dirtyBadge.textContent = "Saving";
    els.dirtyBadge.className = "badge saving";
    return;
  }
  els.dirtyBadge.textContent = state.dirty ? "Unsaved" : "Saved";
  els.dirtyBadge.className = `badge ${state.dirty ? "dirty" : ""}`;
}

function scheduleAutosave() {
  clearScheduledAutosave();
  state.autosaveTimer = setTimeout(() => {
    autosaveChapter();
  }, AUTOSAVE_DELAY_MS);
}

function clearScheduledAutosave() {
  if (!state.autosaveTimer) return;
  clearTimeout(state.autosaveTimer);
  state.autosaveTimer = null;
}

async function autosaveChapter() {
  state.autosaveTimer = null;
  if (!state.dirty || !selectedChapter()) return;
  try {
    await saveChapter({ silent: true, refresh: false });
  } catch {
    // The badge and status text already explain the save failure.
  }
}

function persistLocalDraft() {
  const chapter = selectedChapter();
  if (!state.book || !chapter) return;
  try {
    localStorage.setItem(
      localDraftKey(state.book.id, chapter.id),
      JSON.stringify({
        title: els.chapterTitleInput.value,
        text: els.chapterEditor.value,
        saved_at: new Date().toISOString(),
      }),
    );
  } catch {
    // Local draft recovery is best effort.
  }
}

function loadLocalDraft(bookId, chapter) {
  if (!bookId || !chapter) return null;
  try {
    const raw = localStorage.getItem(localDraftKey(bookId, chapter.id));
    if (!raw) return null;
    const draft = JSON.parse(raw);
    const draftTime = Date.parse(draft.saved_at || "");
    const chapterTime = Date.parse(chapter.updated_at || "");
    if (!draftTime || (chapterTime && draftTime <= chapterTime)) return null;
    return draft;
  } catch {
    return null;
  }
}

function clearLocalDraft(bookId, chapterId) {
  try {
    localStorage.removeItem(localDraftKey(bookId, chapterId));
  } catch {
    // Best effort.
  }
}

function localDraftKey(bookId, chapterId) {
  return `audiobook-creator:draft:${bookId}:${chapterId}`;
}

function selectedChapter() {
  if (!state.book || !state.selectedChapterId) return null;
  return state.book.chapters.find((chapter) => chapter.id === state.selectedChapterId) || null;
}

function clearWorkspace() {
  state.book = null;
  state.selectedChapterId = null;
  state.dirty = false;
  state.analysis = null;
  renderAll();
}

function removeUnsupportedMasteringUi() {
  document.querySelectorAll(".mastering-panel, #deliveryProfileSelect").forEach((element) => {
    const panel = element.closest(".mastering-panel") || element;
    panel.remove();
  });
}

function detectCharacters(text) {
  const seen = new Set();
  const names = [];
  for (const line of text.split("\n")) {
    const match = line.trim().match(/^\[([^\]\r\n]+)\]\s*/);
    if (!match) continue;
    const name = normalizeCharacterName(match[1]);
    if (name && !seen.has(name)) {
      seen.add(name);
      names.push(name);
    }
  }
  return names;
}

function normalizeCharacterName(value) {
  return String(value || "").replace(/\s+/g, " ").trim();
}

function displayTextTerminology(value) {
  return String(value || "")
    .replace(/\bscripted\b/gi, (match) => match[0] === "S" ? "Staged" : "staged")
    .replace(/\bscripts\b/gi, (match) => match[0] === "S" ? "Texts" : "texts")
    .replace(/\bscript\b/gi, (match) => match[0] === "S" ? "Text" : "text");
}

function formatUsd(value) {
  const number = Number(value || 0);
  return `$${number.toFixed(number >= 10 ? 2 : 3).replace(/0+$/, "").replace(/\.$/, "")}`;
}

function formatMultiplier(value) {
  const number = Number(value || 1);
  return `${Number.isInteger(number) ? number.toFixed(0) : number.toFixed(2).replace(/0+$/, "").replace(/\.$/, "")}x`;
}

function lineCount(text) {
  return Math.max(1, String(text || "").split("\n").length);
}

function setStatus(message) {
  els.statusText.textContent = message;
}

function setAiStatus(message) {
  els.aiStatusText.textContent = message;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value);
}

function debounce(callback, waitMs) {
  let timer = null;
  const debounced = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      callback();
    }, waitMs);
  };
  debounced.flush = () => {
    clearTimeout(timer);
    timer = null;
    callback();
  };
  return debounced;
}
