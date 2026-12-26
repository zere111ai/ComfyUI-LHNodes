const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { randomUUID } = require('node:crypto');
const { test } = require('node:test');
const vm = require('node:vm');

const context = vm.createContext({
    app: { registerExtension() {} }, api: { apiURL: (path) => path },
    crypto: { randomUUID }, URLSearchParams,
});
const source = readFileSync(join(__dirname, '../js/lh_minimax_h3_director.js'), 'utf8');
vm.runInContext(source.replace(/^import .*;\r?\n/gm, '')
    + '\nglobalThis.exports = { DirectorUI, presetPlan, normalizeData };', context);
const { DirectorUI, presetPlan, normalizeData } = context.exports;
context.window = { alert(message) { throw new Error(message); } };
vm.runInContext('uploadFile = async (file) => file.name; probeDuration = async () => 0;', context);

function editor() {
    const ui = Object.create(DirectorUI.prototype);
    ui.data = normalizeData(presetPlan('remix', 5), 5);
    Object.assign(ui.data.references[0], { sourcePath: 'source.mp4', sourceDuration: 12, trimStart: 2, trimEnd: 9 });
    Object.assign(ui.data.references[1], { sourcePath: 'character.png' });
    ui.durationWidget = { name: 'duration_seconds', value: 5 };
    ui.basePromptWidget = { name: 'base_prompt', value: 'OLD PROMPT' };
    ui.node = { widgets: [ui.durationWidget, ui.basePromptWidget, { name: 'director_data', value: '' }], setDirtyCanvas() {} };
    ui.host = { innerHTML: '' };
    ui.tab = 'timeline';
    ui.expandedSections = new Set();
    for (const method of ['closeAliasMenu', 'localize', 'bind', 'scheduleLayout']) ui[method] = () => {};
    return ui;
}

test('library @ candidates import only the selected asset and preserve local edits', async () => {
    const ui = editor();
    const rows = ['Aki', 'Park'].map((name,i) => ({id:name, ref:{name,type:'image',purpose:i?'scene':'identity',
        sourcePath:'lh_h3_library/' + name + '.png', description:'ink', audioRoles:[]}}));
    ui.projectRequest = async () => rows;
    await ui.refreshLibrary();
    const before = ui.data.references.length;
    const candidate = ui.aliasCandidates().find(item => item.alias === '@Aki');
    assert.equal(ui.data.references.length,before);
    const [ref] = ui.importAssets([candidate.row]);
    assert.equal(ui.data.references.length,before + 1);
    assert.equal(ref.end,5);
    assert.equal(ref.timelinePinned,false);
    ref.description = 'local';
    ref.audioRoles.push('test');
    assert.equal(rows[0].ref.audioRoles.length,0);
    assert.equal(ui.importAssets(rows)[0].description,'local');
    assert.equal(ui.data.references.length,before + 2);
    assert.equal(ui.aliasCandidates().filter(x => x.alias === '@Aki').length,1);
    assert.equal(editor().importAssets(rows)[0].description,'ink');
    ui.render();
    assert.match(ui.host.innerHTML,/data-action="global-library"/);
    assert.match(ui.host.innerHTML,/data-action="save-asset"/);
});

test('cancelled batch import does not change existing aliases', () => {
    const ui = editor();
    const before = ui.data.references.length;
    const rows = ['Aki','aki'].map(name => ({id:name,ref:{name,type:'image',sourcePath:'a.png'}}));
    context.window.confirm = () => false;
    assert.equal(ui.importAssets(rows).length,0);
    assert.equal(ui.data.references.length,before);
    context.window.confirm = () => true;
    assert.equal(ui.importAssets(rows)[1].name,'aki_2');
});

test('project save captures full library and settings without changing active media', async () => {
    const ui = editor();
    ui.node.properties = { h3Project: { id: 'a'.repeat(32), name: 'Test project', revision: '00000001' } };
    ui.node.widgets.push({ name: 'width', value: 1344 }, { name: 'height', value: 768 }, { name: 'ref_image_size', value: 'match' });
    let request;
    ui.projectRequest = async (payload) => {
        request = JSON.parse(JSON.stringify(payload));
        return { id: payload.id, name: payload.name, revision: '00000002', missing_media: [] };
    };
    await ui.saveProject();
    assert.equal(request.director_data.references.length, 2);
    assert.equal(request.base_prompt, 'OLD PROMPT');
    assert.equal(request.node_settings.width, 1344);
    assert.equal(request.revision, '00000001');
    assert.equal(ui.node.properties.h3Project.revision, '00000002');
    assert.equal(ui.data.references[0].sourcePath, 'source.mp4');
});

test('blank project starts clean without copying the previous project library', async () => {
    const ui = editor();
    ui.node.properties = { h3Project: { id: 'old', revision: '00000001' } };
    context.window.prompt = () => 'New';
    context.window.confirm = () => true;
    ui.projectRequest = async payload => {
        assert.equal(payload.id, undefined);
        assert.equal(payload.director_data.references.length, 0);
        assert.equal(payload.base_prompt, '');
        return { id: 'fresh', name: 'New', revision: '00000001', missing_media: [] };
    };
    await ui.saveProject(true, true);
    assert.equal(ui.node.properties.h3Project.id, 'fresh');
    assert.equal(ui.data.shots.length, 1);
    assert.equal(ui.activeShot().start, 0);
    assert.equal(ui.data.references.length, 0);
    assert.equal(ui.basePromptWidget.value, '');
});

test('asset library paginates and filters without deleting hidden assets', () => {
    const ui = editor();
    const original = ui.data.references[1];
    ui.data.references = Array.from({ length: 55 }, (_, i) => ({ ...original, id: `r${i}`, name: `Asset_${i}`, purpose: i < 30 ? 'scene' : 'identity' }));
    let markup = ui.sourceMediaStrip();
    assert.equal((markup.match(/class="h3d-source-card /g) || []).length, 24);
    ui.libraryFilter = 'scene';
    ui.libraryPage = 1;
    markup = ui.sourceMediaStrip();
    assert.equal((markup.match(/class="h3d-source-card /g) || []).length, 6);
    ui.librarySearch = 'Asset_29';
    markup = ui.sourceMediaStrip();
    assert.equal((markup.match(/class="h3d-source-card /g) || []).length, 1);
    assert.equal(ui.data.references.length, 55);
    assert.equal(ui.libraryPage, 0);
});

test('director workspace keeps prompt central and asset details in right column', () => {
    const ui = editor();
    ui.data.settings.uiMode = 'director';
    ui.expandedSections = new Set();
    ui.selection = { kind: 'shot', id: ui.data.shots[0].id };
    ui.activeShotId = ui.data.shots[0].id;
    const markup = ui.timelineView();
    const timeline = markup.indexOf('<section class="h3d-timeline-zone">');
    const materials = markup.indexOf('<aside class="h3d-material-zone">');
    const prompt = markup.indexOf('<section class="h3d-prompt-zone">');
    assert.ok(timeline >= 0 && prompt > timeline && materials > prompt);
    assert.equal((markup.match(/class="h3d-material-zone"/g) || []).length, 1);
    ui.activeRefId = ui.data.references[1].id;
    ui.selection = { kind: 'ref', id: ui.activeRefId };
    const selected = ui.timelineView();
    assert.ok(selected.indexOf('选中素材详情') > selected.indexOf('<aside class="h3d-material-zone">'));
    assert.match(selected, /h3d-prompt-zone/);
    assert.match(selected, /h3d-ref-detail/);
    assert.match(selected, /h3d-source-tile/);
    const tile = ui.sourceCard(ui.data.references[1]);
    assert.match(tile, /data-action="preview-media"/);
    assert.doesNotMatch(tile, /h3d-source-actions|Source crop/);
});

test('font size retains large readability choices after save and reload', () => {
    const ui = editor();
    ui.data.settings.uiFontSize = 32;
    const restored = normalizeData(JSON.parse(JSON.stringify(ui.data)), 5);
    assert.equal(restored.settings.uiFontSize, 32);
    ui.render();
    assert.match(ui.host.innerHTML, /minmax\(260px,18fr\) minmax\(0,49fr\) minmax\(0,33fr\)/);
    assert.match(ui.host.innerHTML, /value="36"/);
});

test('project rail keeps selection across inspector switches and supports long timelines', () => {
    const ui = editor();
    ui.data.settings.uiMode = 'director';
    ui.data.shots[0].end = 60;
    ui.batchShots = new Set([ui.data.shots[0].id]);
    ui.addShot();
    assert.equal(ui.duration(), 65);
    assert.match(ui.host.innerHTML, /data-run-picked >逐镜排队 · 1/);
    assert.match(ui.host.innerHTML, /data-project-action="blank"/);
    ui.inspector = 'settings';
    const markup = ui.timelineView();
    assert.match(markup, /h3d-shot-settings/);
    assert.doesNotMatch(markup, /data-source-card/);
    ui.select('ref', ui.data.references[0].id);
    assert.equal(ui.inspector, 'assets');
    assert.equal(ui.batchShots.size, 1);
});

test('lighting menu covers 38 techniques in six groups and preserves legacy custom values', () => {
    const ui = editor();
    const shot = ui.data.shots[0];
    const menu = ui.presetInput(shot.id, 'lighting', 'Shot lighting', '', true);
    assert.equal((menu.match(/<optgroup /g) || []).length, 6);
    assert.equal((menu.match(/<option /g) || []).length, 40); // 38 techniques, auto, custom
    for (const term of ['Rembrandt', 'butterfly', 'loop lighting', 'short lighting', 'broad lighting', 'volumetric', 'cameo', 'gobo']) assert.ok(menu.includes(term));
    const old = 'soft natural daylight';
    const restored = ui.presetInput(shot.id, 'lighting', 'Shot lighting', old, true);
    assert.match(restored, /value="__custom__" selected/);
    assert.match(restored, /value="soft natural daylight"/);
    shot.lighting = 'window light with directional falloff into the room';
    assert.equal(normalizeData(JSON.parse(JSON.stringify(ui.data)), 5).shots[0].lighting, shot.lighting);
    ui.data.settings.uiLanguage = 'en';
    assert.match(ui.presetInput(shot.id, 'lighting', 'Shot lighting', shot.lighting, true), /Portrait patterns/);
});

test('LoRA trigger field is above shot prompt and persists in both modes', () => {
    const ui = editor();
    const shot = ui.data.shots[0];
    shot.loraTriggers = 'test_trigger, detail';
    for (const override of [false, true]) {
        shot.promptOverrideEnabled = override;
        const field = override ? 'promptOverride' : 'action';
        for (const markup of [ui.shotPromptPane(shot), ui.simpleShotCard(shot, 0)]) {
            assert.ok(markup.indexOf('data-field="loraTriggers"') < markup.indexOf(`data-field="${field}"`));
            assert.match(markup, /test_trigger, detail/);
        }
    }
    assert.equal(normalizeData(JSON.parse(JSON.stringify(ui.data)), 5).shots[0].loraTriggers, shot.loraTriggers);
});

test('director asset grid offers persisted thumbnail sizing and its own scrollbar', () => {
    const ui = editor();
    ui.data.settings.uiMode = 'director';
    ui.data.settings.thumbnailSize = 300;
    const markup = ui.sourceMediaStrip();
    assert.match(markup, /data-thumbnail-size[^>]*value="300"/);
    assert.match(markup, /--h3d-thumbnail-size:300px/);
    const restored = normalizeData(JSON.parse(JSON.stringify(ui.data)), 5);
    assert.equal(restored.settings.thumbnailSize, 300);
    ui.render();
    assert.match(ui.host.innerHTML, /overflow-y:scroll;scrollbar-gutter:stable/);
});

test('reference inspector collapses advanced fields without changing saved values', () => {
    const ui = editor();
    const ref = ui.data.references[1];
    const before = JSON.stringify(ref);
    const markup = ui.referenceInspector(ref);
    const boundary = markup.indexOf('<details class="h3d-reference-advanced"');
    assert.ok(boundary > 0);
    const basic = markup.slice(0, boundary);
    const advanced = markup.slice(boundary);
    for (const field of ['name', 'purpose', 'frameRole', 'description']) assert.match(basic, new RegExp(`data-field="${field}"`));
    for (const field of ['enabled', 'type', 'mode', 'fidelity', 'retention', 'subject', 'start', 'end', 'notes']) {
        assert.doesNotMatch(basic, new RegExp(`data-field="${field}"`));
        assert.match(advanced, new RegExp(`data-field="${field}"`));
    }
    assert.doesNotMatch(advanced.split('>')[0], /\sopen/);
    ui.expandedSections.add(`${ref.id}:reference-advanced`);
    assert.match(ui.referenceInspector(ref), /data-fold="[^"]+:reference-advanced" open/);
    assert.equal(JSON.stringify(ref), before);
    const audio = { ...ref, type: 'audio', audioRoles: ['voice_timbre'] };
    const audioMarkup = ui.referenceInspector(audio);
    assert.ok(audioMarkup.indexOf('data-field="audioMode"') < audioMarkup.indexOf('<details'));
    assert.ok(audioMarkup.indexOf('data-field="audioRetention"') > audioMarkup.indexOf('<details'));
});

test('segment runner queues independent graphs without changing editor timeline', async () => {
    const ui = editor();
    ui.expandedSections = new Set();
    ui.node.id = 157;
    ui.data.settings.uiMode = 'director';
    const original = JSON.stringify(ui.data);
    const submissions = [];
    context.window.confirm = () => true;
    context.window.alert = () => {};
    context.app.graphToPrompt = async () => ({ output: {
        '157': { inputs: { director_data: 'FULL', duration_seconds: 30 } },
        '200': { inputs: { video: ['157', 6], filename_prefix: 'Test' } },
        '999': { inputs: { filename_prefix: 'Unrelated' } },
    }, workflow: { nodes: [{ id: 157, properties: { h3Project: { id: 'original' } }, widgets_values: [30, '', 'FULL'] }] } });
    context.api.fetchApi = async (path, request) => {
        const body = JSON.parse(request.body);
        if (path.endsWith('/segments')) return { ok: true, json: async () => ({ segments: [1, 2].map((index) => ({
            index, start: (index - 1) * 15, end: index * 15, duration: 15, shot_titles: ['Shot'], director_data: { shots: [{ id: `s${index}` }] },
        })) }) };
        submissions.push(body);
        return { ok: true, json: async () => ({ prompt_id: `job${submissions.length}` }) };
    };
    await ui.runSegments();
    assert.equal(submissions.length, 2);
    assert.equal(submissions[0].prompt['157'].inputs.duration_seconds, 15);
    assert.equal(submissions[0].prompt['999'], undefined);
    assert.match(submissions[0].prompt['200'].inputs.filename_prefix, /_seg001$/);
    assert.match(submissions[1].prompt['200'].inputs.filename_prefix, /_seg002$/);
    assert.equal(submissions[1].extra_data.extra_pnginfo.workflow.nodes[0].widgets_values[0], 15);
    assert.equal(submissions[1].extra_data.extra_pnginfo.workflow.nodes[0].properties.h3Project, undefined);
    await ui.runSegments(['shot_1']);
    assert.equal(submissions.length, 2, 'old backend must not queue the whole timeline instead of selected shots');
    assert.equal(JSON.stringify(ui.data), original);
});

test('director node height follows landscape width rather than overflowing content', () => {
    context.cancelAnimationFrame = () => {};
    context.requestAnimationFrame = (callback) => { callback(); return 1; };
    const ui = editor();
    ui.data.settings.uiMode = 'director';
    ui.uiWidget = {};
    ui.node.size = [1600, 3000];
    ui.node.computeSize = () => [1600, 180];
    ui.node.setSize = (size) => { ui.node.size = size; };
    const panel = { scrollHeight: 5000, style: {}, classList: { add() {} } };
    ui.host.querySelector = () => panel;
    DirectorUI.prototype.scheduleLayout.call(ui);
    assert.equal(ui.node.size[1], 900);
    assert.equal(panel.style.height, '714px');
});

test('edit workspace follows source crop without rendering shot controls', () => {
    const ui = editor();
    ui.data.edit.replacements[0].target = 'woman on the right';
    ui.render();
    assert.equal(ui.duration(), 7);
    assert.match(ui.host.innerHTML, /24fps目标 168 帧；H3生成 175 帧/);
    assert.match(ui.host.innerHTML, /人物替换 1/);
    assert.match(ui.host.innerHTML, /角色卡／多视图/);
    assert.doesNotMatch(ui.host.innerHTML, /<b>Shot controls<\/b>/);
    assert.doesNotMatch(ui.host.innerHTML, /<b>Prompt fields<\/b>/);
    assert.match(ui.host.innerHTML, /class="h3d-edit-source"/);
    assert.match(ui.host.innerHTML, /h3d-edit-source\{display:flex;flex-direction:column/);
    const panel = ui.editView();
    assert.ok(panel.indexOf('<video ') < panel.indexOf('data-field="trimStart"'));
    assert.ok(panel.indexOf('<video ') < panel.indexOf('data-field="mediaMode"'));
    const saved = JSON.parse(ui.node.widgets[2].value);
    const restored = normalizeData(saved, 7);
    assert.equal(restored.settings.uiMode, 'edit');
    assert.equal(restored.edit.replacements[0].target, 'woman on the right');
    assert.equal(restored.shots.length, 1);
});

test('manual sound layers render independently and retain descriptions', () => {
    const ui = editor();
    ui.data.edit.sfxMode = 'manual';
    ui.data.edit.sfx = 'A single door closes.';
    ui.render();
    assert.match(ui.host.innerHTML, /data-field="sfx"[^>]*>A single door closes\./);
    assert.doesNotMatch(ui.host.innerHTML, /<textarea[^>]*data-field="ambience"/);
    ui.data.edit.followSource = false;
    ui.durationWidget.value = 4;
    ui.render();
    assert.equal(ui.duration(), 4);
    assert.equal(ui.data.edit.sfx, 'A single door closes.');
});

test('source crop changes update output duration and replacement selection stays explicit', () => {
    const ui = editor();
    const row = ui.data.edit.replacements[0];
    assert.equal(ui.promptReferences().length, 1);
    row.target = 'woman on the right';
    assert.equal(ui.promptReferences().length, 2);
    ui.updateField({ dataset: { target: 'ref', id: ui.data.edit.sourceRefId, field: 'trimEnd' }, type: 'number', value: '8', hasAttribute: () => false });
    assert.equal(ui.duration(), 6);
    assert.equal(row.target, 'woman on the right');
});

test('top-level image upload fills placeholder row and displays its preview', async () => {
    const ui = editor();
    const ref = ui.data.references[1];
    ref.sourcePath = '';
    const row = ui.data.edit.replacements[0];
    row.target = 'woman on the right';
    await ui.acceptFiles([{ name: 'uploaded.png', type: 'image/png' }], { type: 'image' });
    assert.equal(ui.data.references.length, 2);
    assert.equal(row.refId, ref.id);
    assert.equal(ref.sourcePath, 'uploaded.png');
    assert.equal(row.target, 'woman on the right');
    assert.match(ui.editView(), /<img[^>]*uploaded.png/);
});

test('batch image upload creates rows without overwriting existing characters', async () => {
    const ui = editor();
    await ui.acceptFiles([{ name: 'second.png', type: 'image/png' }, { name: 'third.png', type: 'image/png' }], { type: 'image' });
    assert.equal(ui.data.edit.replacements.length, 3);
    assert.equal(ui.data.references[1].sourcePath, 'character.png');
    const paths = ui.data.edit.replacements.map((row) => ui.find('ref', row.refId).sourcePath);
    assert.equal(paths.join(','), 'character.png,second.png,third.png');
});

test('row upload creates its missing image and later replaces only that row', async () => {
    const ui = editor();
    const row = { id: 'empty-row', refId: '', target: 'man on the left', scope: 'face' };
    ui.data.edit.replacements.push(row);
    assert.match(ui.editView(), /data-action="upload-replacement" data-id="empty-row"/);
    await ui.acceptFiles([{ name: 'new.png', type: 'image/png' }], { type: 'image', replacementId: row.id });
    const refId = row.refId;
    await ui.acceptFiles([{ name: 'updated.png', type: 'image/png' }], { type: 'image', refId, replacementId: row.id });
    assert.equal(row.refId, refId);
    assert.equal(ui.find('ref', refId).sourcePath, 'updated.png');
    assert.equal(ui.data.references.length, 3);
    assert.equal(ui.data.edit.replacements.length, 2);
    assert.equal(row.target, 'man on the left');
    assert.equal(ui.data.references[1].sourcePath, 'character.png');
});
