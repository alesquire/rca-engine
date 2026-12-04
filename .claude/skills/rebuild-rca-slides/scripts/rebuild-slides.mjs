import { mkdir, readFile, readdir, rename, writeFile } from 'node:fs/promises';
import { watch } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { basename, dirname, isAbsolute, join, relative, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const slideDirectory = 'docs/rca-engine-ru-slides/';
const repository = fileURLToPath(new URL('../../../../', import.meta.url));
const slides = join(repository, slideDirectory);
const article = join(repository, 'article');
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
    const destination = repoPath.pathname.endsWith('/') ? githubDocuments.replace('/blob/', '/tree/') : githubDocuments;
    token.href = destination + repoPath.pathname + repoPath.search + repoPath.hash;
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
  const [diagram, boundary, table] = tokens;
  if (tokens.length !== 3 || !imageOnly(diagram) || boundary.type !== 'paragraph' || table.type !== 'table') {
    throw new Error('The architecture slide needs a diagram, scope note, and implementation table.');
  }
  linkProjectDocuments([boundary, table]);
  return '<div class="industry-comparison">\n' + render([diagram]) + '\n'
    + '<div class="industry-matrix">\n<div class="industry-boundary">' + render([boundary]) + '</div>\n'
    + '<div class="industry-matrix-scroll">\n' + render([table]) + '</div>\n</div>\n</div>';
}

function developmentWorkflowBody(tokens) {
  const [architecture] = tokens;
  const topologyIndex = tokens.findIndex((token, index) => index > 0 && imageOnly(token));
  const result = tokens.slice(1, topologyIndex);
  const topology = tokens[topologyIndex];
  const [toolsHeading, tools, checksHeading, checks, ...evidence] = tokens.slice(topologyIndex + 1);
  if (!architecture || !imageOnly(architecture) || !topology
      || toolsHeading?.type !== 'heading' || tools?.type !== 'list'
      || checksHeading?.type !== 'heading' || checks?.type !== 'table') {
    throw new Error('The development slide needs architecture, topology, tools, checks, and notebook evidence.');
  }
  const gallery = [];
  for (const token of evidence) {
    if (imageOnly(token)) gallery.push({ figure: token, notes: [] });
    else if (token.type === 'paragraph' && gallery.length) gallery.at(-1).notes.push(token);
    else throw new Error('Notebook evidence needs images followed by optional captions.');
  }
  linkProjectDocuments([...result, tools, checks, ...evidence]);
  const showFigure = (figure, notes = []) => '<figure class="diagram">' + inline(figure)
    + '<figcaption>' + escape(figure.tokens[0].text) + render(notes) + '</figcaption></figure>';
  return '<div class="development-architecture">\n' + showFigure(architecture) + '\n</div>\n'
    + '<div class="development-result">\n' + render(result) + showFigure(topology) + '\n</div>\n'
    + '<div class="development-layout">\n<div>\n' + render([toolsHeading, tools]) + '\n</div>\n'
    + '<div>\n' + render([checksHeading, checks]) + '\n</div>\n</div>\n'
    + '<details class="development-evidence"><summary>График аномалий и матрицы сходства</summary>\n'
    + '<div class="development-figures">\n' + gallery.map(({ figure, notes }) => showFigure(figure, notes)).join('\n') + '\n</div>\n</details>';
}

function anomalyClassificationBody(tokens) {
  const [takeaway, examples, method, policies] = tokens;
  if (tokens.length !== 4 || takeaway.type !== 'paragraph' || !imageOnly(examples)
      || method.type !== 'list' || policies.type !== 'table') {
    throw new Error('The anomaly classification slide needs a takeaway, example plot, method, and policy table.');
  }
  linkProjectDocuments([takeaway, method, policies]);
  return '<div class="anomaly-takeaway">' + render([takeaway]) + '</div>\n'
    + '<div class="anomaly-classification-layout">\n' + render([examples]) + '\n'
    + '<div class="anomaly-policy">\n' + render([method, policies]) + '</div>\n</div>';
}

function roadmapBody(tokens) {
  const separator = tokens.findIndex((token) => token.type === 'hr');
  const roadmap = separator === -1 ? tokens : tokens.slice(0, separator);
  const afterRoadmap = separator === -1 ? [] : tokens.slice(separator + 1);
  const output = [];
  let insideStage = false;
  for (const token of roadmap) {
    if (token.type === 'heading' && token.depth === 2) {
      if (insideStage) output.push('</article>');
      const title = inline(token);
      const phase = /^(Этап [A-Z])\. (.+)$/u.exec(title);
      output.push('<article>');
      if (phase) output.push('<p><span class="phase">' + phase[1] + '</span></p>');
      output.push('<h3>' + (phase ? phase[2] : title) + '</h3>');
      insideStage = true;
    } else {
      output.push(render([token]).replace(/^<p><strong>Gate:<\/strong>/, '<p class="gate">Gate:'));
    }
  }
  if (insideStage) output.push('</article>');
  return '<div class="roadmap">\n' + output.join('\n') + '\n</div>\n' + render(afterRoadmap);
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
  switch (name.slice(3)) {
    case 'problem':
    case 'summary': body = summaryBody(content); break;
    case 'cartservice-topology': body = caseStudyBody(content); break;
    case 'status': body = statusBody(content); break;
    case 'industry-architecture': body = industryArchitectureBody(content); break;
    case 'development-workflow': body = developmentWorkflowBody(content); break;
    case 'anomaly-classification': body = anomalyClassificationBody(content); break;
    case 'anomaly-model-training':
      linkProjectDocuments(content);
      body = summaryBody(content);
      break;
    case 'data-model':
      linkProjectDocuments(content);
      body = render(content);
      break;
    case 'roadmap': body = roadmapBody(content); break;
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

async function writeIfChanged(target, content) {
  const bytes = Buffer.from(content);
  const existing = await readFile(target).catch((error) => {
    if (error.code !== 'ENOENT') throw error;
    return null;
  });
  if (existing?.equals(bytes)) return false;
  const temporary = join(dirname(target), '.' + basename(target) + '-' + process.pid + '.tmp');
  await writeFile(temporary, bytes);
  await rename(temporary, target);
  return true;
}

async function buildArticle() {
  const sources = (await readdir(slides)).filter((file) => filePattern.test(file)).sort();
  const pages = sources.map((file) => join(slides, file.slice(0, -3) + '.html'));
  const [template, sharedStyles, articleStyles, ...html] = await Promise.all([
    readFile(join(slides, 'article-template.html'), 'utf8'),
    readFile(join(slides, 'slides.css'), 'utf8'),
    readFile(join(slides, 'article.css'), 'utf8'),
    ...pages.map((file) => readFile(file, 'utf8')),
  ]);
  const assets = new Map();
  const nav = [];
  const ids = new Set();
  const sections = html.map((page, index) => {
    const cover = basename(pages[index]) === '00-cover.html';
    const match = cover
      ? page.match(/<header class="cover">[\s\S]*?<\/header>/)
      : page.match(/<section class="section" id="([^"]+)">[\s\S]*?<\/section>(?=\s*<\/main>)/);
    if (!match) throw new Error('Cannot find article content in ' + basename(pages[index]));
    const id = cover ? 'cover' : match[1];
    if (ids.has(id)) throw new Error('Duplicate article section ID: ' + id);
    ids.add(id);
    if (!cover) {
      const number = basename(pages[index]).slice(0, 2);
      const title = match[0].match(/<h2>([\s\S]*?)<\/h2>/)?.[1];
      if (!title) throw new Error('Cannot find the title of article section ' + id);
      nav.push('<a href="#' + id + '"><em>' + number + '</em>' + title.replace(/<\/?a\b[^>]*>/gi, '') + '</a>');
    }
    const content = cover ? match[0].replace('<header class="cover">', '<header class="cover" id="cover">') : match[0];
    return content.replace(/(<(?:a|img)\b[^>]*?\b(href|src)=")([^"]+)"/gi, (original, start, attribute, value) => {
      if (/^(?:[a-z][a-z\d+.-]*:|\/\/|#|\?)/i.test(value)) return original;
      const url = new URL(value, pathToFileURL(pages[index]));
      const source = fileURLToPath(url);
      const repoPath = relative(repository, source);
      if (isAbsolute(repoPath) || repoPath === '..' || repoPath.startsWith('..' + sep)) {
        throw new Error('Article resource is outside the repository: ' + value);
      }
      const suffix = url.search + url.hash;
      if (attribute === 'href') {
        return start + '../' + repoPath.split(sep).map(encodeURIComponent).join('/') + suffix + '"';
      }
      const name = basename(source);
      const key = name.toLowerCase();
      if (assets.has(key) && assets.get(key).source !== source) {
        throw new Error('Article images share the filename ' + name);
      }
      assets.set(key, { name, source });
      return start + 'assets/' + encodeURIComponent(name) + suffix + '"';
    }).replace(/\r\n/g, '\n');
  });
  const images = await Promise.all([...assets.values()].map(async ({ name, source }) => ({
    name, content: await readFile(source),
  })));
  const navigationMarker = '<!-- ARTICLE_NAV -->';
  const sectionsMarker = '<!-- ARTICLE_SECTIONS -->';
  if (template.split(navigationMarker).length !== 3 || template.split(sectionsMarker).length !== 2) {
    throw new Error('The article template needs two navigation slots and one content slot.');
  }
  const page = template.replaceAll(navigationMarker, () => nav.join('\n'))
    .replace(sectionsMarker, () => sections.join('\n'));
  const assetsDirectory = join(article, 'assets');
  await mkdir(assetsDirectory, { recursive: true });
  const resources = await Promise.all([
    writeIfChanged(join(article, 'article.css'), sharedStyles.trimEnd() + '\n\n' + articleStyles.trimEnd() + '\n'),
    ...images.map(({ name, content }) => writeIfChanged(join(assetsDirectory, name), content)),
  ]);
  const changed = await writeIfChanged(join(article, 'index.html'), page);
  console.log((changed || resources.some(Boolean) ? 'Built: ' : 'Up to date: ') + 'article/index.html');
}

async function build(file) {
  const name = file.slice(0, -3);
  const sourcePath = join(slides, file);
  const target = join(slides, name + '.html');
  const [source, page] = await Promise.all([readFile(sourcePath, 'utf8'), readFile(target, 'utf8')]);
  const html = updatePage(name, page, source);
  const changed = html !== page && await writeIfChanged(target, html);
  console.log((changed ? 'Built: ' : 'Up to date: ') + name + '.html');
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

async function reportArticle() {
  try {
    await buildArticle();
  } catch (error) {
    console.error('article/index.html: ' + error.message);
    if (!watching) process.exitCode = 1;
  }
}

const sources = (await readdir(slides)).filter(selected).sort();
if (!sources.length) throw new Error('No matching Markdown slide sources.');
let slidesReady = true;
for (const file of sources) {
  if (!await report(file)) slidesReady = false;
}
if (slidesReady) await reportArticle();
else if (!watching) process.exitCode = 1;

if (watching) {
  const pending = new Map();
  let queue = Promise.resolve();
  watch(slides, (_, file) => {
    if (!file) return;
    const isSlide = selected(file);
    const isResource = /^(?:article-template\.html|article\.css|slides\.css)$|\.(?:png|svg|jpe?g|gif|webp)$/i.test(file);
    if (!isSlide && !isResource) return;
    clearTimeout(pending.get(file));
    pending.set(file, setTimeout(() => {
      pending.delete(file);
      queue = queue.then(async () => {
        if (!isSlide || await report(file)) await reportArticle();
      });
    }, 250));
  });
  console.log('Watching slide Markdown and article resources. Press Ctrl+C to stop.');
}
