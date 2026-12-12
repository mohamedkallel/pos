import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { ApiService, SaasCapability } from '../services/api.service';

/** The API remains the authority for entitlement checks; this only guides navigation. */
export const planFeatureGuard = (capability: SaasCapability): CanActivateFn => () => {
  const api = inject(ApiService);
  const router = inject(Router);
  const destination = router.createUrlTree(['/paywall'], { queryParams: { feature: capability } });
  const cached = api.saasSubscription();
  if (cached) return api.isPlanLocked(capability) ? destination : true;
  return api.getSaasSubscription().pipe(
    map(() => (api.isPlanLocked(capability) ? destination : true)),
    catchError(() => of(true)),
  );
};
