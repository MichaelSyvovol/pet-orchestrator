# Changelog

## [0.3.1](https://github.com/MichaelSyvovol/pet-orchestrator/compare/v0.3.0...v0.3.1) (2026-12-20)


### Documentation

* add README banner ([#13](https://github.com/MichaelSyvovol/pet-orchestrator/issues/13)) ([9c2fa6e](https://github.com/MichaelSyvovol/pet-orchestrator/commit/9c2fa6e61fd6d2999d77b7bbab6cc8bc4abcd186))

## [0.3.0](https://github.com/MichaelSyvovol/pet-orchestrator/compare/v0.2.0...v0.3.0) (2026-12-15)


### Features

* add Sir Bit, a pixel knight pet ([#11](https://github.com/MichaelSyvovol/pet-orchestrator/issues/11)) ([c677c2c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/c677c2cf8c7870219b3374a16a097ab9ec1ab852))
* add Whisk, a tabby cat pet ([#10](https://github.com/MichaelSyvovol/pet-orchestrator/issues/10)) ([bfa7260](https://github.com/MichaelSyvovol/pet-orchestrator/commit/bfa72600594a80216103e29f26f4fec1fb0a7033))

## [0.2.0](https://github.com/MichaelSyvovol/pet-orchestrator/compare/v0.1.0...v0.2.0) (2026-12-12)


### Features

* add Rotor, a drone pet, and a pet size menu ([#8](https://github.com/MichaelSyvovol/pet-orchestrator/issues/8)) ([a2e55c0](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a2e55c004b4a3830125332bc3a3e289a4fa6d1bf))

## [0.1.0](https://github.com/MichaelSyvovol/pet-orchestrator/compare/v0.1.0...v0.1.0) (2026-12-12)


### ⚠ BREAKING CHANGES

* **alerts:** petctl decide and cancel with --by telegram need --code.

### Features

* add approval queue with first-answer-wins and auto-skip ([b27e0c3](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b27e0c35d33f5e5cd520dc0af8f649964906d39b))
* add floating pet window, tray and hotkey ([28035f2](https://github.com/MichaelSyvovol/pet-orchestrator/commit/28035f2d35334c589ac0adefc83007eaf8c3657c))
* add local broker for hooks and approvals ([a411fe7](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a411fe7b18d03baddef308ab0f1fda6a3955628f))
* add local event history with retention ([fb3f756](https://github.com/MichaelSyvovol/pet-orchestrator/commit/fb3f75683680ad3c752fee861cf75d224e8d3919))
* add project scaffold and settings ([7b9c798](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7b9c798ee6ea4698276c9a7f37d8596bc5f0498b))
* add SessionStart hook and hook settings snippet ([010f191](https://github.com/MichaelSyvovol/pet-orchestrator/commit/010f191544624c58b933fee81dfaf7c450a17f8e))
* add speech bubble and inbox panel ([9097b6b](https://github.com/MichaelSyvovol/pet-orchestrator/commit/9097b6b34af36d968827b2aaaddf64411a8d8bf7))
* aggregate pet state and order the inbox ([58c24e3](https://github.com/MichaelSyvovol/pet-orchestrator/commit/58c24e323dd195c1b34b7bcc642642fce038304a))
* **alerts:** send masked, cut Telegram alerts with an alert log ([10578fd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/10578fd25027d503d3e5d69390cf7bc1c6d4afbf))
* **app:** send stale and digest alerts, queue status checks, and add chat, dictate and Pause to the paws ([524297d](https://github.com/MichaelSyvovol/pet-orchestrator/commit/524297d6eda1f56b7f8822f9afb5fe0a8a5c536c))
* **app:** warn on the pet and Telegram when the daily cost estimate passes the threshold ([4c9aa32](https://github.com/MichaelSyvovol/pet-orchestrator/commit/4c9aa32e6f6bc509f23386d233d9e6b3ac6db1ee))
* **app:** wire celebrate, eyes, quiet mode, stale alerts and the morning digest ([b0dbd46](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b0dbd46c20813b9c9f6bc9234985fe36cd0a0d9c))
* **app:** wire orchestrator chat, dispatch cards, messaging, pause and Telegram alerts ([7d26102](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7d2610259f9df40cf5cf82edfd52b4146808d15a))
* **app:** wire the cost meter, history viewer, Start with Windows, paw menus and drop ([7b402df](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7b402df85de6018b29c5f2575c27e1d0c6823477))
* **atlas:** validate extra atlas cell size and frame counts ([991da06](https://github.com/MichaelSyvovol/pet-orchestrator/commit/991da068c6d46ca49df4ca3b551cbb6e935fda0d))
* **autostart:** add a Startup-folder shortcut and python -m petorch ([e348a3d](https://github.com/MichaelSyvovol/pet-orchestrator/commit/e348a3dfc93007c2013300b54109f58fdf49e0d7))
* **broker:** add dispatch, messaging, pause and Telegram-bound decisions to the broker and petctl ([75e8478](https://github.com/MichaelSyvovol/pet-orchestrator/commit/75e847892682f1f564daf4077de98edc3b146283))
* **config:** add orchestrator, worker cap, cost and Telegram settings ([e328ae8](https://github.com/MichaelSyvovol/pet-orchestrator/commit/e328ae8af50d2cb22dfaab6e961cc55f60d96c05))
* **costs:** read today's usage estimate from ccusage ([83c7f86](https://github.com/MichaelSyvovol/pet-orchestrator/commit/83c7f865d08b4c1ae3e05fb04e242e1d0b0da239))
* **costwarn:** warn once a day when the cost estimate passes the threshold ([593d9bd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/593d9bd405e6866c70cc1a8da6cb63cce0fb0d0f))
* **digest:** build the morning digest and stale alerts from code ([fe4025c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/fe4025c685d893df3eb90556b290e61d16eefe76))
* **dispatch:** enforce dispatch rules in code with cap, worktree and cancel ([b1d6b1e](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b1d6b1efe60c78762c92fc5926749a360ab8d4d4))
* **eyes:** pick where the pet looks and read session window rects ([a8cfa31](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a8cfa31bab25c583eb33d958dbf242d984a4db59))
* jump to a session's terminal or attach to it ([0dd8f11](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0dd8f115362813353f4a2b397c686e5d05281942))
* load Codex pet atlases with fallbacks ([c897449](https://github.com/MichaelSyvovol/pet-orchestrator/commit/c897449a2674b264121649dc411022a2d8cf1341))
* merge claude agents polling and hooks into a session table ([7036c21](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7036c21dff96ece2c47497b396feacbcad927396))
* **msgqueue:** queue owner messages and deliver only to idle background sessions ([ff78aa1](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ff78aa1c131198045129ecf3e425bb458b97a261))
* orchestrator chat, workers, Telegram alerts and pet extras ([1e4a93c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/1e4a93c335d401242552f5020524e307ee6c11d2))
* **orchestrator:** run daily orchestrator chat turns with queue and Opus fallback ([d4d9505](https://github.com/MichaelSyvovol/pet-orchestrator/commit/d4d950563ef3e010b7e49a635125b68f6e61d73e))
* pet orchestrator core (pet, sessions, approvals, navigation) ([a787b10](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a787b10b10c553a04b065bf9e459acbb827e40b4))
* **reactions:** detect fixed test runs and add transient pet states ([42ce691](https://github.com/MichaelSyvovol/pet-orchestrator/commit/42ce69197b6f9da9b5cad2c1ef78d9549b0d1528))
* **state:** make the sleep window configurable ([8c994aa](https://github.com/MichaelSyvovol/pet-orchestrator/commit/8c994aa7528d1dc01f21ab4822639c8a267318b6))
* **streamjson:** parse stream-json turns and detect fallback-worthy failures ([d503c98](https://github.com/MichaelSyvovol/pet-orchestrator/commit/d503c98914cdadd68e3f21b4150417cbb3f92f09))
* **telegram:** add the orchestrator-tg launcher, off by default ([0a88c24](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0a88c242884490ebfbefd90539279b911a5e473e))
* **transcript:** read a session's trimmed final assistant message ([2612d51](https://github.com/MichaelSyvovol/pet-orchestrator/commit/2612d51b896d659f49c96c4319f84f5ec2eb117e))
* **ui:** accept dropped folders under D:\work only ([0c5bcbd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0c5bcbdad4901787c8ef8c530153f8735651c7d1))
* **ui:** add an Open button and the session folder to inbox items ([884a960](https://github.com/MichaelSyvovol/pet-orchestrator/commit/884a96079264d1aede4fe2edb5aa9bf3138a559e))
* **ui:** add code-drawn confetti and a timed notice ([47b8230](https://github.com/MichaelSyvovol/pet-orchestrator/commit/47b823035ee2482367c7333e4b0ce231e4394cf0))
* **ui:** add paw hover detection and paw menus ([86fa34f](https://github.com/MichaelSyvovol/pet-orchestrator/commit/86fa34fca8d72eaeb37786366d50af08a49d4104))
* **ui:** add the cost meter window ([345d813](https://github.com/MichaelSyvovol/pet-orchestrator/commit/345d813541587be6ac87f6579edbdefdf7e4bf68))
* **ui:** add the event history viewer ([81c214b](https://github.com/MichaelSyvovol/pet-orchestrator/commit/81c214bf05b21368bec49d7192f3ff52423d3f62))
* **ui:** add the orchestrator chat panel ([0347399](https://github.com/MichaelSyvovol/pet-orchestrator/commit/03473996c8ad4af7adfeb02073ef9ed473057f99))
* **ui:** quiet speech-bubble popups, themed inbox and bundled pets ([#4](https://github.com/MichaelSyvovol/pet-orchestrator/issues/4)) ([2e32062](https://github.com/MichaelSyvovol/pet-orchestrator/commit/2e32062594f84257f891575e82cf4856ac91c51a))
* **voice:** add Dictate, which focuses the chat input and sends Win+H once ([6df4fbe](https://github.com/MichaelSyvovol/pet-orchestrator/commit/6df4fbe4d0de1ae524195b353d6f6b66ac9ad419))
* wire the pet app and add petctl ([bedeb4e](https://github.com/MichaelSyvovol/pet-orchestrator/commit/bedeb4ef5f18eefe44bdb884eee13acfce4e4551))


### Bug Fixes

* **alerts:** require a one-time confirmation code for Telegram decisions and cancels ([88a53b8](https://github.com/MichaelSyvovol/pet-orchestrator/commit/88a53b8eddbaaeea9bb80bb38131544499c5ddb1))
* **app:** count inbox items in the badge and flag hook token mismatches ([0ba9071](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0ba907146f56972669f3f2b792f07e8e5d104675))
* **app:** escape tooltips, gate Telegram on the cost threshold, keep the quiet digest, and stop polling on shutdown ([519c0f2](https://github.com/MichaelSyvovol/pet-orchestrator/commit/519c0f2fe0565cf29ad1856395d29dddacb176cf))
* **app:** guard Cancel, late chat results, Telegram re-entry and failed over-cap decisions ([e4461e7](https://github.com/MichaelSyvovol/pet-orchestrator/commit/e4461e7d496e819d79843bb8d73b2e3a988dbeb5))
* **app:** keep the cost toast silent in quiet mode ([a6169b6](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a6169b6289606e058431e416a1cc21a07f917457))
* **app:** report a failed Win+H send, mark dispatched Stops before celebrating, and stop a 403 test from flaking ([7db7186](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7db71866f58dd83733f180b899c2078928616385))
* **approvals:** derive timeout text and hook timeout from approval_timeout_s ([a12d66d](https://github.com/MichaelSyvovol/pet-orchestrator/commit/a12d66dd388a7cb75f7e19cf2678845fa0f5a750))
* **app:** write a rotating log file and surface settings errors in the tray ([0cc1651](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0cc16516bdce1dd144042b5d02521afa9b478a41))
* **atlas:** reject malformed pet metadata without crashing startup ([36b6145](https://github.com/MichaelSyvovol/pet-orchestrator/commit/36b61454c85483ee81b2236945c14345f8664995))
* **autostart:** double typographic quotes and raise OSError without APPDATA ([8a6f741](https://github.com/MichaelSyvovol/pet-orchestrator/commit/8a6f7413f4796fe7ad60934c2ed469c7d1dcf852))
* **broker:** clear the token-mismatch count after an authorised hook ([f815917](https://github.com/MichaelSyvovol/pet-orchestrator/commit/f81591741cdd02c27a4cf994e9b2f7b50de05a6c))
* **broker:** refuse messages and final reads for sessions under C:\work or device paths ([9357c8c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/9357c8c14b9f9a45e15e631a0e4f30a30ba7b990))
* **broker:** resolve approvals answered in the terminal ([7aa95e3](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7aa95e30b59ae9b3d6a1e3452d35e4ec454cf229))
* **broker:** stop logging client disconnects as errors ([3260ccd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/3260ccd972b73f56f3acb18121833c6b17a41302))
* cache sprite frames and show the inbox badge ([563319b](https://github.com/MichaelSyvovol/pet-orchestrator/commit/563319b106cb94134c87c7a8c524ec49ca4077b6))
* **chat:** defer the day roll until the reply ends ([c78031a](https://github.com/MichaelSyvovol/pet-orchestrator/commit/c78031a3336b734187a52921a48f9fa571001adb))
* **config:** fall back to defaults for out-of-range or non-finite values ([db476ee](https://github.com/MichaelSyvovol/pet-orchestrator/commit/db476ee1175afee30cf25c0365b82e75fb8c0194))
* **config:** point default sprite paths to D:\work\assets ([b46156c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b46156c33b53c2bee45e49c3d2ed2e3c536842ec))
* **costs:** keep today's last good total when a refresh fails ([76ad408](https://github.com/MichaelSyvovol/pet-orchestrator/commit/76ad408ce15283a7bc13e3a4072cd5be6be6bb1d))
* **costs:** stamp refresh attempts when they start and pass ccusage errors through CostWatch ([cf91381](https://github.com/MichaelSyvovol/pet-orchestrator/commit/cf91381b95b58e8dd758a8378b07b63e2cb1028a))
* **dispatch:** place -w before -n, give workers an empty PETORCH_TOKEN, expire over-cap cards and resolve session cwds before git ([b8f74e9](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b8f74e95d29c5a95d11195a404ebad8ba039faa2))
* **dispatch:** recheck pause at launch, allow-list deciders, git outside the lock ([b042c9a](https://github.com/MichaelSyvovol/pet-orchestrator/commit/b042c9ac223c7db264e8c8f49787584b83bcb338))
* fall back to defaults for wrong-type settings ([0c709bb](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0c709bbcd716add7b879443950cf71766f931e51))
* guard double decisions in the bubble ([bb90c4a](https://github.com/MichaelSyvovol/pet-orchestrator/commit/bb90c4aab69b2532185f16924a157c96217a507c))
* harden msgqueue failure paths and refuse every non-clean transcript path string ([ec54871](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ec548712c4a1942311f06dd6f269add96393c03d))
* **hooks:** stay silent when the pet is not running ([#3](https://github.com/MichaelSyvovol/pet-orchestrator/issues/3)) ([12f2cbe](https://github.com/MichaelSyvovol/pet-orchestrator/commit/12f2cbe83114edcc6f655207b1a34e745d439cfe))
* ignore non-object hook input ([d432cd8](https://github.com/MichaelSyvovol/pet-orchestrator/commit/d432cd8441f42f2e29289ab79321a964e40aa101))
* **inbox:** show blocked sessions as an inbox item instead of a waiting pet ([11bfdaf](https://github.com/MichaelSyvovol/pet-orchestrator/commit/11bfdafbe276a613568d1a16c628feca842061c1))
* keep inbox items visible and save only the window position ([26f4492](https://github.com/MichaelSyvovol/pet-orchestrator/commit/26f4492420c9a67f825ff39ba36d26f0b80dcdad))
* log swallowed exceptions in broker and focus ([18af7fa](https://github.com/MichaelSyvovol/pet-orchestrator/commit/18af7fabeb601014416fc99511f420e5e709b6bf))
* map agents states and lock the session table ([043debc](https://github.com/MichaelSyvovol/pet-orchestrator/commit/043debc91f807c939c7a504fead5864fefa6c738))
* **msgqueue:** label relayed messages by the sender's role ([def742c](https://github.com/MichaelSyvovol/pet-orchestrator/commit/def742c30a519f442371aba205ae374bcabc03cd))
* never reuse a pending approval id ([40875e6](https://github.com/MichaelSyvovol/pet-orchestrator/commit/40875e6bccf9ec16b72d28bc354c3557725d004e))
* **orchestrator:** fail closed without a broker token and run chat and Telegram in their own folder ([03064d7](https://github.com/MichaelSyvovol/pet-orchestrator/commit/03064d72124ec999f49e514fe5a8dbcf241512ac))
* **orchestrator:** unblock stdin, add close(), pass role token in child env ([1716e9f](https://github.com/MichaelSyvovol/pet-orchestrator/commit/1716e9fd37ec364f1bd0da737d014cdacba30134))
* **petctl:** never fall back to the owner token when PETORCH_TOKEN is set ([82ee28f](https://github.com/MichaelSyvovol/pet-orchestrator/commit/82ee28f76325135181603c64ec4d93eb16215e6f))
* **petctl:** never send broker calls through a proxy ([147d38e](https://github.com/MichaelSyvovol/pet-orchestrator/commit/147d38e8e51dfd51155742052612f27499f38702))
* **petctl:** record petctl decisions as "cli" ([53cde65](https://github.com/MichaelSyvovol/pet-orchestrator/commit/53cde652b8b0dde5bcb918737766d551016cb259))
* **petctl:** write UTF-8 to piped stdout and run as a module ([0fd8a64](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0fd8a64561f0685736d0ca578fbb074034e75022))
* read the port from config.json in the hook and snippet ([92b1980](https://github.com/MichaelSyvovol/pet-orchestrator/commit/92b19801d1b743904e109520c561881dd0f96d92))
* refuse a taken port and clear approval status ([ce2545f](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ce2545fd524f361fb8c2fd9602c25f1c00d22c0e))
* scrub nested token fields from history ([7b02ebd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/7b02ebdfbf1d7e8ab8a756c72167ec7410197726))
* send alerts and pump pipe writes outside locks, harden transcript path check ([0879c28](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0879c288e85b8700e6ff57b54f15b1ca365b4a02))
* **sessions:** keep hook status while a request is held or the poll state is unknown ([ebdbd6f](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ebdbd6f46a1070342dceadf152f38ed93bbefe6d))
* stabilise merged sessions and harden agents parsing ([c01e70b](https://github.com/MichaelSyvovol/pet-orchestrator/commit/c01e70baa0d0abc05882b2b2f9c688fc3a2a4d95))
* **telegram:** start claude directly in a minimized console, not via cmd start ([ac278c9](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ac278c9a80c06f75dcb4ff92df0057c46b864671))
* **ui:** make Accept, Skip and Open mouse-only ([f3927ea](https://github.com/MichaelSyvovol/pet-orchestrator/commit/f3927eade0d5ecf64af2c6d7e7ad0bac1597ab32))
* **ui:** pin the shown approval and hold buttons after the rows change ([62e663d](https://github.com/MichaelSyvovol/pet-orchestrator/commit/62e663d74427cac658373236a6fbc86c963f2ca4))
* **ui:** scroll the inbox panel, show an empty state and keep it off the taskbar ([17f5df8](https://github.com/MichaelSyvovol/pet-orchestrator/commit/17f5df8825c6f74dcdeddacdb71aba4c478dc056))
* **ui:** show "&lt;1m" instead of a frozen seconds age ([5029954](https://github.com/MichaelSyvovol/pet-orchestrator/commit/50299547ee761396a6d364064675a76c2fee30d7))
* **ui:** show the full command before it can be accepted ([f93fbfd](https://github.com/MichaelSyvovol/pet-orchestrator/commit/f93fbfd9bc4d51dd39770b03305aa8b80a09b142))
* **ui:** wrap unbroken text and put item buttons on their own row ([0961fe2](https://github.com/MichaelSyvovol/pet-orchestrator/commit/0961fe29bd8f146d42b86e52291e317537d01677))
* validate attach ids and report launch failures ([e73f435](https://github.com/MichaelSyvovol/pet-orchestrator/commit/e73f4359992bdabab2f6f9719859068d232d00f6))


### Performance Improvements

* keep the SessionStart hook under its startup budget ([8188115](https://github.com/MichaelSyvovol/pet-orchestrator/commit/8188115d0cc501c10f23c61ea71dae3bf48859c3))
* run the SessionStart hook by path on the base interpreter ([8f4c796](https://github.com/MichaelSyvovol/pet-orchestrator/commit/8f4c796a687e8a88acb8834965754b7032081c90))
* shorten the SessionStart hook timeout ([ac0aefb](https://github.com/MichaelSyvovol/pet-orchestrator/commit/ac0aefbc1aa9bf97c8508ef08225c326d8785e90))


### Documentation

* add an MIT license, a security policy and a README pitch for going public ([#5](https://github.com/MichaelSyvovol/pet-orchestrator/issues/5)) ([c94ccd3](https://github.com/MichaelSyvovol/pet-orchestrator/commit/c94ccd313b1da919bd6a745e84b408292fe9e16a))
* **agents:** say the owner merges the hooks entries instead of pasting ([88adb4d](https://github.com/MichaelSyvovol/pet-orchestrator/commit/88adb4d1e56fe4554abb79f2ccbf15e8f56237e3))
* describe the Telegram confirmation code and the orchestrator folder ([19a79a6](https://github.com/MichaelSyvovol/pet-orchestrator/commit/19a79a6a1e53895e08a0fd8164fddf2b02c8394e))
* **readme:** explain merging the hooks block and running with the pet off ([4997fc9](https://github.com/MichaelSyvovol/pet-orchestrator/commit/4997fc9a1560cca435c4c6045a532afe0f70b5dd))
