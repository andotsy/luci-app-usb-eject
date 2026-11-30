'use strict';
// SPDX-License-Identifier: MIT
'require view';
'require rpc';
'require poll';
'require ui';
'require dom';

const getStatus = rpc.declare({ object: 'usb-eject', method: 'status' });
const eject = rpc.declare({ object: 'usb-eject', method: 'eject', params: [ 'device' ] });
const restore = rpc.declare({ object: 'usb-eject', method: 'restore', params: [ 'device' ] });

function driveName(drive) {
	const labels = (drive.volumes || []).map(volume => volume.label).filter(Boolean);
	return labels.join(', ') || drive.model || drive.device;
}

function usageBar(volume) {
	const used = volume.used;
	const available = volume.available;
	const percent = used + available ? Math.round(100 * used / (used + available)) : 0;
	return [
		E('div', {
			'class': 'cbi-progressbar',
			'style': 'max-width: 24rem; margin-top: .5rem',
			'role': 'progressbar',
			'aria-label': _('Disk space used for %s').format(volume.label || volume.partition),
			'aria-valuemin': 0,
			'aria-valuemax': 100,
			'aria-valuenow': percent
		}, E('div', { 'style': 'width: %d%%'.format(percent) })),
		E('div', {}, _('%s used · %s available').format(
			'%1024.1mB'.format(used), '%1024.1mB'.format(available)))
	];
}

function describeDrive(drive, showUsage) {
	const details = [drive.device, drive.model, '%1000.2mB'.format(drive.capacity)].filter(Boolean);
	const volumes = (drive.volumes || []).map(volume => {
		const targets = (volume.mountpoints || []).join(', ');
		const path = targets ? _('%s mounted at %s').format(volume.partition, targets)
			: _('%s unmounted').format(volume.partition);
		const row = [volume.label, volume.filesystem, path].filter(Boolean);
		const usage = showUsage && volume.used != null && volume.available != null ? usageBar(volume) : [];
		return E('div', { 'style': 'margin-top: .5rem' }, [E('div', {}, row.join(' · ')), ...usage]);
	});
	return E('div', {}, [
		E('strong', {}, driveName(drive)),
		E('div', {}, details.join(' · ')),
		...volumes
	]);
}

return view.extend({
	handleSave: null,
	handleSaveApply: null,
	handleReset: null,

	load: getStatus,

	renderDrive: function(drive, pending) {
		const services = (drive.containers || []).slice();
		if (drive.samba)
			services.push(_('Samba shares'));
		const summary = [describeDrive(drive, true)];
		if (services.length)
			summary.push(E('p', { 'style': 'margin: .75rem 0 0' },
				_('Will stop for eject: %s').format(services.join(', '))));
		if (drive.blocked)
			summary.push(E('p', { 'style': 'margin: .75rem 0 0' }, drive.blocked));

		const buttons = [];
		if (L.hasViewPermission() && !drive.blocked && (!pending || drive.selected)) {
			buttons.push(E('button', {
				'class': 'btn cbi-button-negative',
				'click': () => this.confirmEject(drive, services)
			}, _('Eject USB disk')));
			if (drive.restoreReady)
				buttons.push(' ', E('button', {
					'class': 'btn cbi-button-positive',
					'click': () => this.runAction(restore, drive.key)
				}, _('Restart stopped services')));
		}

		return E('div', { 'class': 'cbi-page-actions' }, E('div', {
			'style': 'float: none; margin: 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem; text-align: left'
		}, [E('div', {}, summary), buttons.length ? E('div', {}, buttons) : null]));
	},

	confirmEject: function(drive, services) {
		ui.showModal(_('Eject USB disk'), [
			describeDrive(drive, false),
			E('p', {}, services.length
				? _('Stop %s and safely remove this drive?').format(services.join(', '))
				: _('Safely remove this drive?')),
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'btn', 'click': ui.hideModal }, _('Cancel')),
				' ',
				E('button', {
					'class': 'btn cbi-button-negative',
					'click': () => {
						ui.hideModal();
						return this.runAction(eject, drive.key);
					}
				}, _('Eject'))
			])
		]);
	},

	renderStatus: function(state) {
		if (state.busy)
			return [E('p', { 'role': 'status' }, _('Working…'))];

		const elements = [];
		const disks = state.disks || [];
		const pending = state.pending;

		if (state.error)
			elements.push(E('div', { 'class': 'alert-message error', 'role': 'alert' }, state.error));
		if (pending) {
			if (pending.safe)
				elements.push(E('p', { 'role': 'status' }, [
					E('strong', {}, _('Safe to unplug')), ' · ', pending.name
				]));
			else if (!disks.some(drive => drive.restoreReady)) {
				const mounts = (pending.mountpoints || []).join(', ');
				elements.push(E('p', { 'role': 'status' }, mounts
					? _('Reconnect %s and wait for its mounts at %s.').format(pending.name, mounts)
					: _('Reconnect %s to finish this eject.').format(pending.name)));
			}
			const services = (pending.restore || []).slice();
			if (pending.restoreSamba)
				services.push(_('Samba shares'));
			if (services.length)
				elements.push(E('p', {}, _('Services to restart: %s').format(services.join(', '))));
		}
		if (!disks.length && !pending && !state.error)
			elements.push(E('p', {}, _('No USB drives connected.')));
		return elements.concat(disks.map(drive => this.renderDrive(drive, pending)));
	},

	runAction: function(action, key) {
		dom.content(this.panel, this.renderStatus({ busy: true }));
		return action(key).then(result => {
			if (result.error)
				ui.addNotification(null, E('p', {}, result.error), 'danger');
			return this.refresh();
		}).catch(error => {
			ui.addNotification(null, E('p', {}, error.message), 'danger');
			return this.refresh();
		});
	},

	refresh: function() {
		return getStatus().then(state => dom.content(this.panel, this.renderStatus(state)));
	},

	render: function(state) {
		this.panel = E('div', {}, this.renderStatus(state));
		poll.add(() => this.refresh(), 5);
		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('USB Eject')),
			this.panel
		]);
	}
});
