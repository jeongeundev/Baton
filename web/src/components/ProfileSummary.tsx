import type { MaskedProfile } from "@/types/api";

export default function ProfileSummary({ profile }: { profile: MaskedProfile }) {
  return (
    <section className="space-y-4 text-sm">
      <div>
        <p className="font-medium text-neutral-900">{profile.institution_name}</p>
        <p className="mt-1 text-neutral-600">
          {profile.holder.name} · {profile.holder.birth_date} · {profile.holder.address}
        </p>
        <p className="mt-1 text-neutral-500">
          {profile.holder.phone} · {profile.holder.mobile} · {profile.holder.email}
        </p>
      </div>
      <dl className="grid gap-3 sm:grid-cols-3">
        <div>
          <dt className="text-neutral-500">계좌</dt>
          <dd className="mt-1 space-y-1 text-neutral-700">
            {profile.accounts.map((account) => (
              <span key={account.account_num} className="block">
                {account.account_num} · {account.prod_name}
              </span>
            ))}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">조회 기간</dt>
          <dd className="mt-1 tabular-nums text-neutral-700">
            {profile.period.from_date}–{profile.period.to_date}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">거래 건수</dt>
          <dd className="mt-1 text-neutral-700">{profile.transaction_count}건</dd>
        </div>
      </dl>
      <p className="border-t border-neutral-200 pt-3 text-xs leading-relaxed text-neutral-500">
        마이데이터 표준 규격의 합성 데이터입니다 — 실제 계좌를 연결하지 않습니다. 허브가 보관하는
        것은 이 요약뿐이고 거래 상세는 각 기관에 남습니다.
      </p>
    </section>
  );
}
