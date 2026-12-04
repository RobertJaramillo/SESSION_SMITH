"""Exercise real cookie sessions, two-user consent, and cross-campaign isolation."""
import asyncio
import json
import time
import unittest
from uuid import uuid4

from backend.accounts import accounts
from backend.tests._asgi_client import request_raw


class AccountTests(unittest.TestCase):
    def run_scenario(self, fn):
        asyncio.run(fn())

    def test_owner_can_delete_a_campaign_and_it_disappears_for_everyone(self):
        async def scenario():
            # Its own source address, so these sign-ups don't use up the shared rate limit.
            async def call(method, path, body=None, cookie='', expected=200):
                code, headers, raw = await request_raw(method,path,body=body,headers={'cookie':cookie},client='delete-test')
                response = json.loads(raw)
                self.assertEqual(code,expected,response)
                return response.get('data'), headers.get('set-cookie','').split(';')[0]

            suffix = uuid4().hex
            emails = [f'{name}{suffix}@example.com' for name in ('owner','player','invitee')]
            owner, player, invitee = [(await call('POST','/v1/auth/register',{'name':'U','email':email,'password':'strong-password-x'}))[1] for email in emails]
            campaign,_ = await call('POST','/v1/campaigns',{'name':'Doomed'},owner,201)
            cid = campaign['campaignId']
            for email in emails[1:]:
                await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email},owner)
            pending,_ = await call('GET','/v1/invitations',cookie=player)
            await call('POST',f"/v1/invitations/{pending[0]['id']}/accept",{},player)
            job,_ = await call('POST',f'/v1/campaigns/{cid}/notes',{'content':'The council raised taxes.','sessionNumber':'1'},owner,202)

            await call('DELETE',f'/v1/campaigns/{cid}',cookie=player,expected=403)
            await call('DELETE',f'/v1/campaigns/{cid}',cookie=invitee,expected=404)
            await call('DELETE',f'/v1/campaigns/{cid}',cookie=owner)

            for cookie in (owner, player):
                sections,_ = await call('GET','/v1/campaigns',cookie=cookie)
                self.assertNotIn(cid,[c['campaignId'] for section in sections for c in section['campaigns']])
                await call('GET',f'/v1/campaigns/{cid}',cookie=cookie,expected=404)
            await call('GET',f"/v1/jobs/{job['jobId']}",cookie=owner,expected=404)
            self.assertEqual((await call('GET','/v1/invitations',cookie=invitee))[0],[])
            await call('DELETE',f'/v1/campaigns/{cid}',cookie=owner,expected=404)
        self.run_scenario(scenario)

    def test_accounts_friends_and_campaign_invitation_lifecycle(self):
        async def scenario():
            async def call(method, path, body=None, cookie='', expected=200, extra=None):
                code, headers, raw = await request_raw(method,path,body=body,headers={'cookie':cookie,**(extra or {})})
                response = json.loads(raw)
                self.assertEqual(code,expected,response)
                return response.get('data'), headers.get('set-cookie','').split(';')[0]

            suffix = uuid4().hex
            email_a, email_b = f'a{suffix}@example.com', f'b{suffix}@example.com'
            a, ca = await call('POST','/v1/auth/register',{'name':'Alice','email':email_a.upper(),'password':'strong-password-a'})
            b, cb = await call('POST','/v1/auth/register',{'name':'Bob','email':email_b,'password':'strong-password-b'})
            self.assertNotIn('password_hash',a)
            code,headers,_ = await request_raw('POST','/v1/auth/login',body={'email':email_a,'password':'strong-password-a'})
            self.assertEqual(code,200)
            self.assertIn('HttpOnly',headers['set-cookie'])
            self.assertIn('SameSite=lax',headers['set-cookie'])
            await call('GET','/v1/campaigns',expected=401)
            await call('POST','/v1/auth/login',{'email':email_a,'password':'wrong-password'},expected=401)
            _, logged_in = await call('POST','/v1/auth/login',{'email':email_a,'password':'strong-password-a'})
            await call('GET','/v1/auth/me',cookie=logged_in)
            await call('POST','/v1/auth/register',{'name':'Other','email':email_a,'password':'strong-password-a'},expected=409)
            await call('POST','/v1/friends',{'email':email_a},ca,400)
            f,_ = await call('POST','/v1/friends',{'email':email_b},ca)
            await call('POST','/v1/friends',{'email':email_a},cb,409)
            await call('POST',f"/v1/friends/{f['id']}/accept",{},ca,404)
            await call('POST',f"/v1/friends/{f['id']}/accept",{},cb)
            friends,_ = await call('GET','/v1/friends',cookie=ca)
            self.assertEqual(friends[0]['status'],'accepted')
            await call('POST','/v1/campaigns',{'name':'   '},ca,422)
            campaign,_ = await call('POST','/v1/campaigns',{'name':'Owned world'},ca,201)
            cid = campaign['campaignId']
            self.assertEqual(campaign['owner']['id'],a['id'])
            await call('GET',f'/v1/campaigns/{cid}',cookie=cb,expected=404)
            await call('GET','/v1/campaigns/campaign_ashes_of_kestrel_vale',cookie=ca,expected=404)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':'not-an-email'},ca,422)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email_b,'role':'owner'},ca,422)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email_b,'role':'viewer'},ca,422)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email_b,'role':'player'},ca)
            pending,_ = await call('GET','/v1/invitations',cookie=cb)
            inv = pending[0]['id']
            await call('POST',f'/v1/invitations/{inv}/accept',{},ca,404)
            await call('POST',f'/v1/invitations/{inv}/accept',{},cb)
            await call('POST',f'/v1/invitations/{inv}/accept',{},cb,404)
            sections,_ = await call('GET','/v1/campaigns',cookie=cb)
            self.assertEqual(sections[1]['campaigns'][0]['role'],'player')
            self.assertEqual(sections[1]['campaigns'][0]['players'], [{'id':b['id'], 'name':'Bob'}])
            await call('GET',f'/v1/campaigns/{cid}/canon-events',cookie=cb)
            for path in ('workspace','entries','world-export','memory-proposals','session-prep','jobs'):
                await call('GET',f'/v1/campaigns/{cid}/{path}',cookie=cb,expected=403)
            await call('PATCH',f'/v1/campaigns/{cid}',{'name':'Hijacked'},cb,403)
            await call('POST',f'/v1/campaigns/{cid}/notes',{'content':'A secret','sessionNumber':'1'},cb,403)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':'other@example.com'},cb,403)
            submitted,_ = await call('POST',f'/v1/campaigns/{cid}/notes',{'content':'The council raised taxes.','sessionNumber':'1'},ca,202)
            await call('GET',f"/v1/jobs/{submitted['jobId']}",cookie=cb,expected=403)
            proposals,_ = await call('GET',f'/v1/campaigns/{cid}/memory-proposals',cookie=ca)
            self.assertTrue(proposals)
            await call('PATCH',f"/v1/memory-proposals/{proposals[0]['id']}",{'action':'approve'},cb,403)
            # Approval never publishes secrets by default, and visibility is enforced server-side.
            approved,_ = await call('PATCH',f"/v1/memory-proposals/{proposals[0]['id']}",{'action':'approve'},ca)
            canon_id = approved['createdCanonId']
            canon_path = f'/v1/campaigns/{cid}/canon-events'
            owner_canon,_ = await call('GET',canon_path,cookie=ca)
            self.assertEqual(next(row for row in owner_canon if row['id']==canon_id)['visibility'],'private')
            player_canon,_ = await call('GET',canon_path,cookie=cb)
            self.assertNotIn(canon_id,[row['id'] for row in player_canon])
            item_path = f'{canon_path}/{canon_id}'
            await call('PATCH',item_path,{'visibility':'shared'},cb,403)
            await call('PATCH',item_path,{'visibility':'public'},ca,422)
            other,_ = await call('POST','/v1/campaigns',{'name':'Other owned world'},ca,201)
            await call('PATCH',f"/v1/campaigns/{other['campaignId']}/canon-events/{canon_id}",{'visibility':'shared'},ca,404)
            await call('PATCH',item_path,{'visibility':'shared'},ca)
            player_canon,_ = await call('GET',canon_path,cookie=cb)
            self.assertIn(canon_id,[row['id'] for row in player_canon])
            await call('PATCH',item_path,{'visibility':'private'},ca)
            player_canon,_ = await call('GET',canon_path,cookie=cb)
            self.assertNotIn(canon_id,[row['id'] for row in player_canon])
            if len(proposals)>1:
                shared,_ = await call('PATCH',f"/v1/memory-proposals/{proposals[1]['id']}",{'action':'approve','visibility':'shared'},ca)
                player_canon,_ = await call('GET',canon_path,cookie=cb)
                self.assertIn(shared['createdCanonId'],[row['id'] for row in player_canon])
            await call('DELETE',f'/v1/campaigns/{cid}/members/{a["id"]}',cookie=ca,expected=404)
            await call('DELETE',f'/v1/campaigns/{cid}/members/{b["id"]}',cookie=ca)
            await call('GET',f'/v1/campaigns/{cid}',cookie=cb,expected=404)
            await call('DELETE',f"/v1/friends/{f['id']}",cookie=ca)
            await call('POST','/v1/auth/logout',{},cb)
            await call('GET','/v1/auth/me',cookie=cb,expected=401)
            await call('POST','/v1/auth/logout',{},ca,403,{'origin':'https://evil.example'})
            with accounts.transaction() as sql:
                sql('UPDATE account_sessions SET expires_at=%s WHERE user_id=%s',(time.time()-1,a['id']))
            await call('GET','/v1/auth/me',cookie=ca,expected=401)
        self.run_scenario(scenario)

    def test_invitation_before_signup_expiry_decline_and_revoke(self):
        async def scenario():
            suffix = uuid4().hex
            async def call(method,path,body=None,cookie='',expected=200):
                code,headers,raw = await request_raw(method,path,body=body,headers={'cookie':cookie})
                self.assertEqual(code,expected,raw)
                return json.loads(raw).get('data'),headers.get('set-cookie','').split(';')[0]
            _,owner = await call('POST','/v1/auth/register',{'name':'Owner','email':f'owner{suffix}@example.com','password':'long-enough-password'})
            campaign,_ = await call('POST','/v1/campaigns',{'name':'Invites'},owner,201)
            cid=campaign['campaignId']; email=f'new{suffix}@example.com'
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email,'role':'player'},owner)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email},owner,409)
            _,peer = await call('POST','/v1/auth/register',{'name':'New','email':email,'password':'long-enough-password'})
            invites,_=await call('GET','/v1/invitations',cookie=peer)
            await call('DELETE',f"/v1/invitations/{invites[0]['id']}",cookie=peer)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email},owner)
            invites,_=await call('GET','/v1/invitations',cookie=peer)
            with accounts.transaction() as sql:
                sql('UPDATE campaign_invitations SET expires_at=0 WHERE id=%s',(invites[0]['id'],))
            await call('POST',f"/v1/invitations/{invites[0]['id']}/accept",{},peer,404)
            await call('POST',f'/v1/campaigns/{cid}/invitations',{'email':email},owner)
            invites,_=await call('GET','/v1/invitations',cookie=peer)
            await call('DELETE',f"/v1/invitations/{invites[0]['id']}",cookie=owner)
        self.run_scenario(scenario)

    def test_profile_updates_require_password_and_revoke_old_sessions(self):
        async def scenario():
            async def call(method,path,body=None,cookie='',expected=200):
                code,headers,raw = await request_raw(method,path,body=body,headers={'cookie':cookie})
                self.assertEqual(code,expected,raw)
                return json.loads(raw).get('data'),headers.get('set-cookie','').split(';')[0]
            email=f'profile{uuid4().hex}@example.com'
            _,cookie=await call('POST','/v1/auth/register',{'email':email,'name':'Original','password':'original-password'})
            _,second=await call('POST','/v1/auth/login',{'email':email,'password':'original-password'})
            await call('PATCH','/v1/auth/me',{'email':'not-an-email','currentPassword':'original-password'},cookie,422)
            updated,cookie=await call('PATCH','/v1/auth/me',{'name':'Updated'},cookie)
            self.assertEqual(updated['name'],'Updated')
            await call('PATCH','/v1/auth/me',{'password':'replacement-password','currentPassword':'incorrect'},cookie,403)
            _,new=await call('PATCH','/v1/auth/me',{'password':'replacement-password','currentPassword':'original-password'},cookie)
            await call('GET','/v1/auth/me',cookie=second,expected=401)
            await call('GET','/v1/auth/me',cookie=cookie,expected=401)
            await call('GET','/v1/auth/me',cookie=new)
            await call('POST','/v1/auth/login',{'email':email,'password':'original-password'},expected=401)
            await call('POST','/v1/auth/login',{'email':email,'password':'replacement-password'})
        self.run_scenario(scenario)

    def test_friend_sharing_consent_and_third_party_isolation(self):
        async def scenario():
            async def call(method, path, body=None, cookie='', expected=200):
                code, _, raw = await request_raw(method, path, body=body, headers={'cookie': cookie})
                self.assertEqual(code, expected, raw)
                return json.loads(raw).get('data')

            suffix = uuid4().hex
            users = []
            for name in ('Owner', 'Friend', 'Stranger'):
                email = f'{name.lower()}{suffix}@example.com'
                code, headers, raw = await request_raw('POST', '/v1/auth/register', body={
                    'name': name, 'email': email, 'password': 'long-enough-password',
                })
                self.assertEqual(code, 200, raw)
                users.append((json.loads(raw)['data'], headers['set-cookie'].split(';')[0]))
            (owner, ca), (peer, cb), (_, cc) = users
            await call('GET', '/v1/friends', expected=401)
            await call('POST', '/v1/friends', {'email': peer['email']}, expected=401)
            await call('POST', '/v1/friends', {'email': f'missing{suffix}@example.com'}, ca, 404)
            friendship = await call('POST', '/v1/friends', {'email': f"  {peer['email'].upper()}  "}, ca)
            fid = friendship['id']
            for cookie, incoming, other in ((ca, False, peer), (cb, True, owner)):
                self.assertEqual(await call('GET', '/v1/friends', cookie=cookie), [
                    {'id': fid, 'incoming': incoming, 'status': 'pending', 'user': other},
                ])
            self.assertEqual(await call('GET', '/v1/friends', cookie=cc), [])
            await call('POST', f'/v1/friends/{fid}/accept', {}, cc, 404)
            await call('DELETE', f'/v1/friends/{fid}', cookie=cc, expected=404)
            await call('POST', f'/v1/friends/{fid}/accept', {}, cb)
            await call('POST', f'/v1/friends/{fid}/accept', {}, cb, 404)

            campaign = await call('POST', '/v1/campaigns', {'name': 'Shared world'}, ca, 201)
            cid = campaign['campaignId']
            # Becoming friends alone must not grant campaign access.
            await call('GET', f'/v1/campaigns/{cid}', cookie=cb, expected=404)
            await call('POST', f'/v1/campaigns/{cid}/invitations', {'email': peer['email'], 'role': 'player'}, ca)
            invitation = (await call('GET', '/v1/invitations', cookie=cb))[0]
            iid = invitation['id']
            self.assertEqual(invitation['campaignName'], 'Shared world')
            self.assertEqual(await call('GET', '/v1/invitations', cookie=cc), [])
            await call('POST', f'/v1/invitations/{iid}/accept', {}, cc, 404)
            await call('DELETE', f'/v1/invitations/{iid}', cookie=cc, expected=404)
            await call('GET', f'/v1/campaigns/{cid}/members', cookie=cc, expected=404)
            await call('GET', f'/v1/campaigns/{cid}', cookie=cb, expected=404)
            await call('POST', f'/v1/invitations/{iid}/accept', {}, cb)
            self.assertEqual(await call('GET', '/v1/invitations', cookie=cb), [])
            self.assertEqual((await call('GET', f'/v1/campaigns/{cid}', cookie=cb))['role'], 'player')
            await call('GET', f'/v1/campaigns/{cid}/canon-events', cookie=cb)
            await call('GET', f'/v1/campaigns/{cid}/workspace', cookie=cb, expected=403)
            await call('POST', f'/v1/campaigns/{cid}/invitations', {'email': owner['email']}, cb, 403)
            await call('DELETE', f'/v1/campaigns/{cid}/members/{owner["id"]}', cookie=cb, expected=403)
            await call('POST', f'/v1/campaigns/{cid}/invitations', {'email': peer['email']}, ca, 409)
            # Friendship and campaign membership have independent lifecycles.
            await call('DELETE', f'/v1/friends/{fid}', cookie=cb)
            self.assertEqual(await call('GET', '/v1/friends', cookie=ca), [])
            self.assertEqual(await call('GET', '/v1/friends', cookie=cb), [])
            await call('GET', f'/v1/campaigns/{cid}', cookie=cb)
            await call('DELETE', f'/v1/campaigns/{cid}/members/{peer["id"]}', cookie=ca)
            await call('GET', f'/v1/campaigns/{cid}/canon-events', cookie=cb, expected=404)
            # A removed friendship can be requested again, declined, or cancelled.
            for remover in (cb, ca):
                pending = await call('POST', '/v1/friends', {'email': peer['email']}, ca)
                await call('DELETE', f'/v1/friends/{pending["id"]}', cookie=remover)
                await call('POST', f'/v1/friends/{pending["id"]}/accept', {}, cb, 404)
        self.run_scenario(scenario)

    def test_transfer_to_accepted_friend_preserves_single_owner_and_revokes_old_controls(self):
        async def scenario():
            async def call(method, path, body=None, cookie='', expected=200):
                code, headers, raw = await request_raw(method, path, body=body, headers={'cookie': cookie})
                response = json.loads(raw)
                self.assertEqual(code, expected, response)
                return response.get('data'), headers.get('set-cookie', '').split(';')[0]
            suffix = uuid4().hex
            a, ca = await call('POST', '/v1/auth/register', {'name':'Old GM', 'email':'a'+suffix+'@example.com', 'password':'strong-password-a'})
            b, cb = await call('POST', '/v1/auth/register', {'name':'New GM', 'email':'b'+suffix+'@example.com', 'password':'strong-password-b'})
            c, cc = await call('POST', '/v1/auth/register', {'name':'Other', 'email':'c'+suffix+'@example.com', 'password':'strong-password-c'})
            campaign, _ = await call('POST', '/v1/campaigns', {'name':'Transferred world'}, ca, 201)
            cid = campaign['campaignId']
            path = f'/v1/campaigns/{cid}/transfer-ownership'
            await call('POST', path, {'friendId':a['id']}, ca, 400)
            await call('POST', path, {'friendId':b['id']}, ca, 400)
            pending, _ = await call('POST', '/v1/friends', {'email':b['email']}, ca)
            await call('POST', path, {'friendId':b['id']}, ca, 400)
            await call('POST', f"/v1/friends/{pending['id']}/accept", {}, cb)
            await call('POST', f'/v1/campaigns/{cid}/invitations', {'email':c['email']}, ca)
            invitations, _ = await call('GET', '/v1/invitations', cookie=cc)
            invitation = next(i for i in invitations if i['campaign_id']==cid)
            await call('POST', path, {'friendId':c['id']}, ca, 400)
            await call('POST', path, {'friendId':b['id']}, ca)
            new, _ = await call('GET', f'/v1/campaigns/{cid}', cookie=cb)
            self.assertEqual(new['owner']['id'], b['id'])
            self.assertEqual(new['role'], 'owner')
            old, _ = await call('GET', f'/v1/campaigns/{cid}', cookie=ca)
            self.assertEqual(old['role'], 'player')
            await call('PATCH', f'/v1/campaigns/{cid}', {'name':'No longer allowed'}, ca, 403)
            await call('GET', f'/v1/campaigns/{cid}/entries', cookie=ca, expected=403)
            await call('POST', path, {'friendId':a['id']}, ca, 403)
            await call('DELETE', f"/v1/invitations/{invitation['id']}", cookie=ca, expected=404)
            await call('DELETE', f"/v1/invitations/{invitation['id']}", cookie=cb)
            await call('PATCH', f'/v1/campaigns/{cid}', {'name':'New owner edited'}, cb)
            with accounts.transaction() as sql:
                self.assertEqual(len(sql("SELECT user_id FROM campaign_access WHERE campaign_id=%s AND role='owner'", (cid,)).fetchall()), 1)
        asyncio.run(scenario())
