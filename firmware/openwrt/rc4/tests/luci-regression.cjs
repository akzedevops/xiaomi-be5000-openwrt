#!/usr/bin/env node
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

async function main() {
    const { network, wireless, status, acl, version } = JSON.parse(fs.readFileSync(0, "utf8"));
    const classes = [];
    const requests = [];
    const context = {
        L: {
            resolveDefault: (promise, fallback) => promise.catch(() => fallback),
            toArray: (value) => Array.isArray(value) ? value : value == null ? [] : [value],
        },
        rpc: {
            declare: (spec) => async () => {
                requests.push(spec);
                if (context.clients instanceof Error)
                    throw context.clients;
                return context.clients;
            },
        },
        baseclass: {
            extend: (methods) => {
                classes.push(methods);
                return { prototype: methods };
            },
        },
        _: (text) => text,
    };
    vm.runInNewContext(`
        String.prototype.format = function (...values) {
            return this.replace(/%[sd]/g, () => values.shift());
        };
        (function () { ${network} })();
    `, context);
    const wifi = classes.find((methods) => typeof methods.getAssocListWithSecurity === "function");
    assert.equal(classes.filter((methods) => methods.getAssocListWithSecurity).length, 1);

    const security = { akm: "SAE", pairwise_cipher: "CCMP" };
    const stations = [
        { mac: "AA:00:00:00:00:01" },
        { mac: "AA:00:00:00:00:02" },
        { mac: "aa:00:00:00:00:03" },
        { mac: "aa:00:00:00:00:04" },
    ];
    context.clients = {
        "aa:00:00:00:00:01": { security, links: [{ address: "aa:00:00:00:00:02" }] },
        "aa:00:00:00:00:03": {},
    };
    const getPeers = (list, ifname, mode = "ap") => wifi.getAssocListWithSecurity.call({
        getAssocList: async () => list,
        getIfname: () => ifname,
        getMode: () => mode,
    });
    assert.equal(await getPeers(stations, "phy0-ap0"), stations);
    assert.equal(requests.length, 1);
    assert.equal(requests[0].object, "hostapd.phy0-ap0");
    assert.equal(requests[0].method, "get_clients");
    assert.equal(stations[0].security, security);
    assert.equal(stations[1].security, security);
    assert.equal(stations[2].security, undefined);
    assert.equal(stations[3].security, undefined);
    console.log("PASS associate WPA security by case-insensitive client and MLO link MAC");

    const bareStations = [{ mac: stations[0].mac }];
    for (const [list, ifname, mode] of [
        [[], "phy0-ap0", "ap"], [bareStations, null, "ap"], [bareStations, "phy0-sta0", "sta"],
    ])
        assert.equal(await getPeers(list, ifname, mode), list);
    assert.equal(requests.length, 1);
    context.clients = Error("RPC unavailable");
    assert.equal(await getPeers(bareStations, "phy0-ap0"), bareStations);
    assert.equal(bareStations[0].security, undefined);
    console.log("PASS preserve stations for missing RPC, non-AP, missing interface and no peers");

    for (const view of [wireless, status]) {
        assert.match(view, /\.getAssocListWithSecurity\(\)/);
        assert.match(view, /\.security\.akm/);
        assert.match(view, /\.security\.pairwise_cipher/);
        assert.doesNotMatch(view, /async function getAssocListWithSecurity\b/);
    }
    const allowed = JSON.parse(acl)["luci-mod-status-index-wifi"].read.ubus;
    assert.deepEqual(allowed["hostapd.*"], ["get_clients"]);
    assert.deepEqual(allowed.iwinfo, ["assoclist"]);
    console.log("PASS both wireless tables use the shared helper and status ACL covers hostapd");

    for (const [uci, running, expected] of [
        [["radio0", "radio1"], undefined, "radio0"],
        ["radio1", undefined, "radio1"],
        [["radio0", "radio1"], "radio1", "radio1"],
        [undefined, undefined, undefined],
    ]) {
        assert.equal(wifi.getWifiDeviceName.call({
            get: () => uci, ubus: () => running,
        }), expected);
    }
    console.log("PASS local LuCI multi-radio lookup retains first UCI radio and live radio precedence");
    if (version != null) {
        assert.match(version, /\bbranch\s*=\s*['"]LuCI['"]/);
        console.log("PASS installed detached LuCI footer uses LuCI");
    }
}

main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
