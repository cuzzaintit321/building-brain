'use strict';
const element = id => document.getElementById(id);
function message(text) {
  element('message').textContent = text;
  element('message').scrollIntoView({block:'nearest'});
}
async function request(path, data) {
  const response = await fetch('/api/' + path, data ? {
    method:'POST', headers:{'Content-Type':'application/json','X-Workspace-Action':'team'},
    body:JSON.stringify(data)
  } : {});
  const result = await response.json();
  if (!response.ok) throw Error(typeof result.detail === 'string' ? result.detail : 'Check your entries.');
  return result;
}
async function run(action) {
  try { await action(); } catch (error) { message(error.message); }
}
function item(list, text) {
  const li = document.createElement('li');
  li.textContent = text;
  element(list).append(li);
  return li;
}
async function refresh() {
  const team = await request('team');
  element('admin').hidden = false;
  element('security').textContent = team.admin_mfa ? 'Administrator MFA enabled.' :
    'Administrator MFA is off. Configure ADMIN_TOTP_SECRET on the server before inviting anyone.';
  element('members').replaceChildren();
  element('events').replaceChildren();
  if (!team.members.length) item('members','No invitations yet.');
  for (const member of team.members) {
    const li = item('members', member.name + ' · ' + member.role + ' · ' + member.status);
    li.append(document.createElement('br'));
    for (const action of ['reset','remove']) {
      const button = document.createElement('button');
      button.textContent = action === 'reset' ? 'Reset access' : 'Remove';
      button.onclick = () => {
        if (confirm('Immediately ' + action + ' access for ' + member.name + '?'))
          run(() => change('team/' + member.name + '/' + action, {}, member.name));
      };
      li.append(button);
    }
  }
  for (const event of team.events)
    item('events', new Date(event.at*1000).toLocaleString()+' · '+event.action+' · '+event.name);
}
async function change(path, data, name) {
  const result = await request(path, data);
  message(result.token ? 'Privately send '+name+' this one-time code (valid for 30 minutes). Open '+
    location.origin+'/static/team.html#join and enter '+result.token : 'Access removed.');
  element('invite').reset();
  await refresh();
}
element('invite').onsubmit = event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target));
  run(() => change('team/invite',data,data.username));
};
element('activate').onsubmit = event => {
  event.preventDefault();
  run(async () => {
    const data = Object.fromEntries(new FormData(event.target));
    data.seed = element('seed').textContent;
    const result = await request('enroll',data);
    element('activate').reset();
    element('seed').textContent = '';
    element('join').hidden = true;
    message('Account ready. Return to Building Brain and sign in as '+result.username+' with your password and authenticator.');
  });
};
if (location.hash === '#join') {
  element('heading').textContent = 'Set up your access';
  element('join').hidden = false;
  element('seed').textContent = Array.from(crypto.getRandomValues(new Uint8Array(32)),
    n => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'[n & 31]).join('');
} else run(refresh);
window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
window.addEventListener('hashchange', () => location.reload());
