import { readFile, readdir, rename, writeFile } from 'node:fs/promises';
import { watch } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const slideDirectory = 'docs/rca-engine-ru-slides/';
const slides = fileURLToPath(new URL('../../../../' + slideDirectory, import.meta.url));
const require = createRequire(import.meta.url);
const githubDocuments = 'https://github.com/alesquire/rca-engine/blob/main';

async function loadMarked() {
  try {
    return await import(pathToFileURL(require.resolve('marked')).href);
  } catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND') throw error;
    const pointer = join(homedir(), '.cache', 'codex-runtimes', 'codex-primary-runtime', 'selected-framework');
    try {
      const runtime = (await readFile(pointer, 'utf8')).trim();
      const entry = join(runtime, 'dependencies', 'node', 'node_modules', 'marked', 'lib', 'marked.esm.js');
      const bundled = await readFile(entry);
      return await import('data:text/javascript;base64,' + bundled.toString('base64'));
    } catch (cause) {
      throw new Error('Install Marked for Node.js or use the Codex runtime with Marked bundled.', { cause });
    }
  }
}

const { Marked } = await loadMarked();
const markdown = new Marked({ breaks: true });
const escape = (text) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const inline = (token) => markdown.parser([{ ...token, type: 'paragraph' }]).trim().slice(3, -4);
const imageOnly = (token) => token.type === 'paragraph' && token.tokens.length === 1 && token.tokens[0].type === 'image';

function render(tokens) {
  return tokens.map((token) => {
    if (imageOnly(token)) return '<figure class="diagram">' + inline(token) + '</figure>\n';
    return markdown.parser([token]);
  }).join('');
}

function coverBody(title, tokens) {
  const content = tokens.filter((token) => !imageOnly(token));
  const groupStart = content.findIndex((token) => token.type === 'heading');
  const intro = content.slice(0, groupStart);
  const groups = content.slice(groupStart);
  if (groupStart < 3 || intro.some((token) => token.type !== 'paragraph')
      || groups.length !== 4
      || groups[0].type !== 'heading' || groups[1].type !== 'list'
      || groups[2].type !== 'heading' || groups[3].type !== 'list') {
    throw new Error('The cover requires an eyebrow, subtitle, and description followed by the two headings and lists.');
  }
  const eyebrow = intro[0];
  const description = intro.at(-1);
  const subtitle = intro.slice(1, -1).map(inline).join('</p>\n<p>');
  function pills(list) {
    return list.items.map((item) => {
      if (item.tokens.length !== 1 || !item.tokens[0].tokens) {
        throw new Error('Each cover list item must be one line of content.');
      }
      return '<span>' + inline(item.tokens[0]) + '</span>';
    }).join('');
  }
  return [
    '<div class="eyebrow">' + inline(eyebrow) + '</div>',
    '<h1>' + inline(title) + '</h1>',
    '<div class="subtitle"><p>' + subtitle + '</p></div>',
    '<p class="description">' + inline(description) + '</p>',
    '<div class="pills">' + pills(groups[1]) + '</div>',
    '<div class="meta">' + pills(groups[3]) + '</div>',
    render(tokens.filter(imageOnly)),
  ].filter(Boolean).join('\n');
}

function summaryBody(tokens) {
  const remaining = [...tokens];
  const output = [];
  if (remaining[0]?.type === 'paragraph' && !imageOnly(remaining[0])) {
    output.push('<p class="lead">' + inline(remaining.shift()) + '</p>');
  }
  const isHeading = (token) => token?.type === 'heading' && token.depth === 2;
  const cards = [];
  function flushCards() {
    if (cards.length) output.push('<div class="grid summary-grid">\n' + cards.splice(0).join('\n') + '\n</div>');
  }
  while (remaining.length) {
    const token = remaining.shift();
    if (isHeading(token) && remaining[0]?.type === 'paragraph' && !imageOnly(remaining[0])) {
      cards.push('<article class="card"><h3>' + inline(token) + '</h3>\n' + render([remaining.shift()]) + '</article>');
      continue;
    }
    flushCards();
    const html = render([token]);
    output.push(token.type === 'paragraph' && /^(?:Основание|Материалы):/u.test(token.text)
      ? html.replace('<p>', '<p class="source">') : html);
  }
  flushCards();
  return output.join('\n');
}

function caseStudyBody(tokens) {
  const [contextHeading, context, incidentHeading, incident, ...rest] = tokens;
  if (contextHeading?.depth !== 2 || incidentHeading?.depth !== 2
      || context?.type !== 'paragraph' || incident?.type !== 'paragraph') return render(tokens);
  return '<div class="case-study-intro">\n'
    + '<section class="case-study-context"><h3>' + inline(contextHeading) + '</h3>\n' + render([context]) + '</section>\n'
    + '<section class="case-study-incident"><h3>' + inline(incidentHeading) + '</h3>\n' + render([incident]) + '</section>\n'
    + '</div>\n' + render(rest);
}

function linkProjectDocuments(tokens) {
  markdown.walkTokens(tokens, (token) => {
    if (token.type !== 'link' || /^(?:[a-z][a-z\d+.-]*:|\/\/|#|\?)/i.test(token.href)) return;
    const repoPath = new URL(token.href, 'https://github.com/' + slideDirectory);
    token.href = githubDocuments + repoPath.pathname + repoPath.search + repoPath.hash;
  });
}

function projectDocuments(tokens) {
  const start = tokens.findIndex((token) => token.type === 'heading' && token.text.trim() === 'Документы проекта');
  if (start < 0) return { content: tokens, panel: '' };
  const nextHeading = tokens.findIndex((token, index) => index > start && token.type === 'heading');
  const end = nextHeading < 0 ? tokens.length : nextHeading;
  const heading = inline(tokens[start]);
  const documentTokens = tokens.slice(start + 1, end);
  linkProjectDocuments(documentTokens);
  const documents = render(documentTokens);
  return {
    content: [...tokens.slice(0, start), ...tokens.slice(end)],
    panel: '<div class="project-documents" role="group" aria-label="' + heading + '">\n'
      + '<div class="project-documents-heading"><span class="project-documents-icon" aria-hidden="true"></span><h3>'
      + heading + '</h3></div>\n<div class="project-documents-links">\n' + documents + '</div>\n</div>\n',
  };
}

function statusBody(tokens) {
  const [takeaway, ...rest] = tokens;
  const label = 'Текущий вывод:';
  if (takeaway?.type !== 'paragraph' || !takeaway.text.startsWith(label)) return render(tokens);
  const text = inline(takeaway).replace(label, '<strong>' + label + '</strong>');
  return '<div class="callout status-takeaway">\n'
    + '<span class="status-takeaway-icon" aria-hidden="true"></span>\n'
    + '<p>' + text + '</p>\n</div>\n' + render(rest);
}

function industryArchitectureBody(tokens) {
  const [diagram, ...matrix] = tokens;
  if (!diagram || !imageOnly(diagram) || matrix.length === 0 || matrix.length % 2 !== 0) {
    throw new Error('Start the architecture slide with a diagram, followed by headings and tables.');
  }
  const groups = [];
  for (let i = 0; i < matrix.length; i += 2) {
    const [heading, table] = matrix.slice(i, i + 2);
    if (heading.type !== 'heading' || table.type !== 'table') {
      throw new Error('Each architecture comparison group needs a heading followed by a table.');
    }
    linkProjectDocuments([table]);
    groups.push('<details name="industry-matrix"' + (i === 0 ? ' open' : '') + '>\n'
      + '<summary>' + inline(heading) + '</summary>\n'
      + '<div class="industry-matrix-scroll">\n' + render([table]) + '</div>\n</details>');
  }
  return '<div class="industry-comparison">\n' + render([diagram]) + '\n'
    + '<div class="industry-matrix">\n' + groups.join('\n') + '\n</div>\n</div>';
}

function developmentWorkflowBody(tokens) {
  const [architecture, resultHeading, verdict, topology, toolsHeading, tools, checksHeading, checks, ...figures] = tokens;
  if (!architecture || !imageOnly(architecture)
      || resultHeading?.type !== 'heading' || verdict?.type !== 'blockquote' || !topology || !imageOnly(topology)
      || toolsHeading?.type !== 'heading' || tools?.type !== 'list'
      || checksHeading?.type !== 'heading' || checks?.type !== 'table'
      || !figures.length || !figures.every(imageOnly)) {
    throw new Error('The development slide needs architecture, a verdict, topology, tools, checks, and notebook figures.');
  }
  linkProjectDocuments([verdict, tools, checks]);
  const showFigure = (figure) => '<figure class="diagram">' + inline(figure)
    + '<figcaption>' + escape(figure.tokens[0].text) + '</figcaption></figure>';
  return '<div class="development-architecture">\n' + showFigure(architecture) + '\n</div>\n'
    + '<div class="development-result">\n' + render([resultHeading, verdict]) + showFigure(topology) + '\n</div>\n'
    + '<div class="development-layout">\n<div>\n' + render([toolsHeading, tools]) + '\n</div>\n'
    + '<div>\n' + render([checksHeading, checks]) + '\n</div>\n</div>\n'
    + '<details class="development-evidence"><summary>График аномалий и матрицы сходства</summary>\n'
    + '<div class="development-figures">\n' + figures.map(showFigure).join('\n') + '\n</div>\n</details>';
}

function updatePage(name, page, source) {
  const [title, ...tokens] = markdown.lexer(source.replace(/^\uFEFF/, '')).filter((token) => token.type !== 'space');
  if (title?.type !== 'heading' || title.depth !== 1) throw new Error('Start the Markdown file with a level-one title.');
  const { content, panel } = projectDocuments(tokens);
  if (name === '00-cover') {
    const cover = /(<header class="cover">)[\s\S]*?(<\/header>)/;
    if (!cover.test(page)) throw new Error('The target HTML page has no cover.');
    return page.replace(cover, (_, start, end) => start + '\n' + coverBody(title, content) + '\n' + panel + end);
  }
  const section = /(<section class="section" id="[^"]+">\s*<header class="section-head"><span class="num">[^<]+<\/span>)\s*<h2>[\s\S]*?<\/section>(?=\s*<\/main>)/;
  if (!section.test(page)) throw new Error('The target HTML page has no slide section.');
  let body;
  switch (name) {
    case '01-summary': body = summaryBody(content); break;
    case '03-cartservice-topology': body = caseStudyBody(content); break;
    case '07-status': body = statusBody(content); break;
    case '09-industry-architecture': body = industryArchitectureBody(content); break;
    case '10-development-workflow': body = developmentWorkflowBody(content); break;
    default: body = render(content);
  }
  return page.replace(section, (_, start) => start + '\n<h2>' + inline(title) + '</h2>\n</header>\n' + body + '\n' + panel + '</section>')
    .replace(/<title>[^<]*<\/title>/, () => '<title>' + escape(title.text) + ' \u00b7 RCA Engine</title>');
}

const filePattern = /^\d{2}-[a-z0-9-]+\.md$/;
const args = process.argv.slice(2);
const watching = args.includes('--watch');
const selection = args.filter((arg) => arg !== '--watch');
if (selection.length > 1 || (selection.length && !/^\d{1,2}$/.test(selection[0]))) {
  throw new Error('Usage: node rebuild-slides.mjs [slide number] [--watch]');
}
const prefix = selection.length ? selection[0].padStart(2, '0') + '-' : '';
const selected = (file) => filePattern.test(file) && file.startsWith(prefix);

async function build(file) {
  const name = file.slice(0, -3);
  const sourcePath = join(slides, file);
  const target = join(slides, name + '.html');
  const [source, page] = await Promise.all([readFile(sourcePath, 'utf8'), readFile(target, 'utf8')]);
  const html = updatePage(name, page, source);
  if (html === page) {
    console.log('Up to date: ' + name + '.html');
    return;
  }
  const temporary = join(dirname(target), '.' + name + '-' + process.pid + '.tmp');
  await writeFile(temporary, html, 'utf8');
  await rename(temporary, target);
  console.log('Built: ' + name + '.html');
}

async function report(file) {
  try {
    await build(file);
  } catch (error) {
    console.error(file + ': ' + error.message);
    return false;
  }
  return true;
}

const sources = (await readdir(slides)).filter(selected).sort();
if (!sources.length) throw new Error('No matching Markdown slide sources.');
for (const file of sources) {
  if (!await report(file) && !watching) process.exitCode = 1;
}
if (watching) {
  const pending = new Map();
  let queue = Promise.resolve();
  watch(slides, (_, file) => {
    if (!file || !selected(file)) return;
    clearTimeout(pending.get(file));
    pending.set(file, setTimeout(() => {
      pending.delete(file);
      queue = queue.then(() => report(file));
    }, 250));
  });
  console.log('Watching Markdown slides. Press Ctrl+C to stop.');
}
