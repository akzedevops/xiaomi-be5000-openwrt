const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const compare = new Intl.Collator('en', { numeric: true }).compare;
const context = {
    baseclass: { extend: methods => methods },
    L: {
        hasSystemFeature: () => false,
        isObject: value => value !== null && typeof value === 'object',
        naturalCompare: compare,
        resource: path => path,
        toArray: value => Array.isArray(value) ? value : value ? [value] : []
    },
    network: {
        instantiateDevice: name => ({
            getName: () => name,
            getSpeed: () => 1000,
            getDuplex: () => 'full',
            getCarrier: () => true,
            getTXBytes: () => 0,
            getRXBytes: () => 0,
            _devstate: () => ({})
        })
    },
    firewall: { getZoneColorStyle: () => '' },
    ui: { itemlist: (node, items) => node },
    uci: { sections: () => [] },
    rpc: { declare: () => null },
    _: text => text,
    E: (tag, attrs, children) => ({ tag, attrs, children })
};
for (const [artifact, { view, cases }] of Object.entries(input.view ? { source: input } : input)) {
    const status = vm.runInNewContext(
        `String.prototype.format = function () { return this.toString(); };
         (function () { ${view} })();`, context);
    for (const { name, board, ports, expected, fallback } of cases) {
        const tree = status.render([fallback ? [] : ports, JSON.stringify(board), [], [], {}, {}]);
        const rendered = Array.from(tree.children, box => box.children[0].children[0]);
        assert.deepEqual(rendered, expected, name);
        console.log(`PASS ${artifact} LuCI render ${name}: ${rendered.join(' ')}`);
    }
}
