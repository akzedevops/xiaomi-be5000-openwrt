# Two-peer AmneziaWG test

These checks build a separate x86-64 User-Mode Linux 6.18.66 kernel and load the same patched AWG sources as the ARM package. They create two AWG peers in disposable guest network namespaces. The host needs a native Linux toolchain with static libc, the kernel build prerequisites, Python 3, static BusyBox, iproute2 and ethtool. The guest uses a RAM filesystem and virtual Ethernet. No host kernel module, TAP interface, router access or root privilege is needed.

Run these commands in a **new writable directory** after the RC5 firmware builder has populated its download cache and feeds.

```sh
cp -a /path/to/rc5/tests/uml/. .
export RC5_BUILD=/path/to/rc5/build
bash build-uml.sh
python3 run.py
```

The runner checks the received byte sequence at both peers, the UDP input-error counters and the module parameter for each case. The packet-socket observer checks for batched encrypted IPv4 datagrams above the virtual link MTU before segmentation. It checks that none occur with batching disabled. The program exits with a failure status if the guest test fails. The [recorded run](verified.txt) used the final RC5 AWG sources. Hardware throughput and the native NPU are separate tests.
