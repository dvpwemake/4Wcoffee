'use strict';
/**
 * Browser-safe GitHub Contents API helpers for the editor "Publish editorial".
 * Copied from CoC (dvpwemake/CoC scripts/github-publish-client.js): one Contents API PUT per file,
 * each keyed by that file's own sha, so a commit to another file never blocks a publish.
 * One change from CoC: reads use cache "no-store". GitHub sends max-age=60, and on 4wave the
 * Latest Beat publish writes data/archive.json shortly before an editorial publish reads it.
 * Second change: an error carries the HTTP status, so a rejected token is told by 401/403 and
 * not by digits in the message (a sha in a 409 message contains "403" often enough).
 * Token stays in sessionStorage only (never committed); fw_gh_pat is the key the PAT fields and Touch ID use.
 */
(function (root) {
  const OWNER = 'dvpwemake';
  const REPO = '4Wcoffee';
  const BRANCH = 'main';
  const TOKEN_KEY = 'fw_gh_pat';

  function getToken() {
    try {
      return sessionStorage.getItem(TOKEN_KEY) || '';
    } catch (e) {
      return '';
    }
  }
  function setToken(t) {
    try {
      if (t) sessionStorage.setItem(TOKEN_KEY, t);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch (e) { /* ignore */ }
  }

  async function api(path, opts) {
    opts = opts || {};
    const token = opts.token || getToken();
    if (!token) throw new Error('GitHub token required (repo scope). Enter once when publishing.');
    const res = await fetch('https://api.github.com' + path, {
      method: opts.method || 'GET',
      cache: 'no-store',
      headers: {
        Accept: 'application/vnd.github+json',
        Authorization: 'Bearer ' + token,
        'X-GitHub-Api-Version': '2022-11-28',
        ...(opts.body ? { 'Content-Type': 'application/json' } : {})
      },
      body: opts.body ? JSON.stringify(opts.body) : undefined
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch (e) {
      data = { raw: text };
    }
    if (!res.ok) {
      const msg = (data && (data.message || data.error)) || res.statusText || 'GitHub API error';
      const err = new Error(msg + (data && data.errors ? ' · ' + JSON.stringify(data.errors) : ''));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function b64EncodeUtf8(str) {
    // Unicode-safe base64
    const bytes = new TextEncoder().encode(str);
    let bin = '';
    bytes.forEach((b) => {
      bin += String.fromCharCode(b);
    });
    return btoa(bin);
  }

  function b64DecodeUtf8(b64) {
    const bin = atob(b64.replace(/\n/g, ''));
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder().decode(bytes);
  }

  async function getFile(path) {
    const data = await api(
      '/repos/' + OWNER + '/' + REPO + '/contents/' + encodeURI(path) + '?ref=' + encodeURIComponent(BRANCH)
    );
    if (!data || !data.content) throw new Error('Empty content for ' + path);
    return { sha: data.sha, text: b64DecodeUtf8(data.content), path };
  }

  async function putFile(path, text, sha, message) {
    return api('/repos/' + OWNER + '/' + REPO + '/contents/' + encodeURI(path), {
      method: 'PUT',
      body: {
        message: message,
        content: b64EncodeUtf8(text),
        branch: BRANCH,
        sha: sha
      }
    });
  }

  async function dispatchWorkflow(workflow, inputs) {
    return api(
      '/repos/' + OWNER + '/' + REPO + '/actions/workflows/' + encodeURIComponent(workflow) + '/dispatches',
      { method: 'POST', body: { ref: BRANCH, inputs: inputs || {} } }
    );
  }

  async function workflowRuns(workflow) {
    return api(
      '/repos/' + OWNER + '/' + REPO + '/actions/workflows/' + encodeURIComponent(workflow) + '/runs?per_page=5'
    );
  }

  root.FwGitHubPublish = {
    OWNER,
    REPO,
    BRANCH,
    TOKEN_KEY,
    getToken,
    setToken,
    getFile,
    putFile,
    dispatchWorkflow,
    workflowRuns,
    b64EncodeUtf8,
    b64DecodeUtf8
  };
})(typeof globalThis !== 'undefined' ? globalThis : window);
