const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const frontend = path.resolve(__dirname, '../frontend');
const html = fs.readFileSync(path.join(frontend, 'index.html'), 'utf8');
const scripts = ['i18n.js', 'main.js'].map(file => fs.readFileSync(path.join(frontend, file), 'utf8'));

function element() {
    const children = new Map();
    const classes = new Set();
    return {
        value: '', checked: false, disabled: false, textContent: '', innerHTML: '',
        classList: {
            add: value => classes.add(value),
            remove: value => classes.delete(value),
            contains: value => classes.has(value),
            toggle: (value, force) => force ? classes.add(value) : classes.delete(value)
        },
        querySelector(selector) {
            if (!children.has(selector)) children.set(selector, element());
            return children.get(selector);
        }
    };
}

function start(fetch) {
    const elements = new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(match => [match[1], element()]));
    elements.get('clear-config-cookie').parentElement = element();
    const notices = [];
    const context = vm.createContext({
        fetch, notices, localStorage: {getItem: () => 'en-US'}, window: null,
        document: {addEventListener() {}, getElementById: id => elements.get(id)}
    });
    context.window = context;
    const run = code => vm.runInContext(code, context);
    scripts.forEach(run);
    run('showToast = (message, type) => notices.push({message, type})');
    return {run, elements, notices};
}

function response(data, ok = true) {
    return {ok, json: async () => data};
}

function deferred() {
    let resolve;
    const promise = new Promise(done => { resolve = done; });
    return {promise, resolve};
}

test('feed and read-later reach record 101 and preserve the matching total', async () => {
    const records = Array.from({length: 101}, (_, i) => ({id: String(i + 1), title: 'Item ' + (i + 1)}));
    const {run, elements} = start(async (url, options) => {
        const {offset, limit} = JSON.parse(options.body);
        return response({status: 'success', total: records.length, data: records.slice(offset, offset + limit)});
    });
    for (const view of ['feed', 'readlater']) {
        const pager = elements.get(view + '-pagination');
        await run(`loadItemPage('${view}')`);
        assert.equal(pager.querySelector('[data-step="1"]').disabled, false);
        await run(`loadItemPage('${view}', 100)`);
        assert.equal(pager.querySelector('.page-range').textContent, '101–101 of 101');
        assert.equal(pager.querySelector('[data-step="1"]').disabled, true);
        assert.equal(pager.querySelector('[data-step="-1"]').disabled, false);
        assert.match(elements.get(view + '-results').innerHTML, /Item 101/);
    }
    assert.equal(elements.get('readlater-count').textContent, '101 records');
    records.pop();
    await run("loadItemPage('readlater')");
    assert.equal(run('itemPages.readlater.offset'), 0);
    assert.equal(elements.get('readlater-count').textContent, '100 records');
});

test('a late response cannot replace results for a newer search', async () => {
    const slow = deferred();
    const {run, elements} = start(async (url, options) => {
        const {query} = JSON.parse(options.body);
        if (query === 'first') return slow.promise;
        return response({status: 'success', data: [{id: 'new', title: 'New result'}], total: 1});
    });
    elements.get('search-input').value = 'first';
    const oldSearch = run('performSearch()');
    elements.get('search-input').value = 'second';
    await run('performSearch()');
    slow.resolve(response({status: 'success', data: [], total: 0}));
    await oldSearch;
    assert.match(elements.get('feed-results').innerHTML, /New result/);
    assert.equal(run('itemPages.feed.total'), 1);
});

test('saving source settings distinguishes retain, replace and explicit clear', async () => {
    const writes = [];
    let rejectSave = false;
    const {run, elements, notices} = start(async (url, options) => {
        if (url === '/api/sources') return response({status: 'success', data: [{id: 'source', credential_status: 'configured'}]});
        assert.equal(url, '/api/sources/source/config');
        writes.push(JSON.parse(options.body));
        return rejectSave ? response({detail: 'Save failed'}, false) : response({status: 'success'});
    });
    await run('loadSources()');
    run("openConfigModal('source')");
    elements.get('input-download-path').value = 'archive';
    await run('submitConfig()');
    assert.equal(writes[0].download_path, 'archive');
    assert.equal(Object.hasOwn(writes[0], 'credential'), false);
    run("openConfigModal('source')");
    elements.get('input-config-cookie').value = 'replacement';
    await run('submitConfig()');
    assert.equal(writes[1].credential, 'replacement');
    run("openConfigModal('source')");
    elements.get('clear-config-cookie').checked = true;
    rejectSave = true;
    await run('submitConfig()');
    assert.equal(writes[2].credential, '');
    assert.equal(notices.at(-1).type, 'error');
    assert.equal(elements.get('modal-config').classList.contains('hidden'), false);
});

test('unfavorite from a feed row uses one delete and changes state only on success', async () => {
    const calls = [];
    let ok = false;
    const {run} = start(async (url, options) => {
        calls.push([url, options.method]);
        return response({}, ok);
    });
    run("state.items = [{id: 'rss:example', is_favorited: true}]");
    await run("removeItemFromAllFolders('rss:example')");
    assert.equal(run('state.items[0].is_favorited'), true);
    ok = true;
    await run("removeItemFromAllFolders('rss:example')");
    assert.equal(run('state.items[0].is_favorited'), false);
    assert.deepEqual(calls, Array(2).fill(['/api/items/rss%3Aexample/favorites', 'DELETE']));
});
